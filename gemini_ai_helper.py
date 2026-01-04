"""
Gemini AI Module for File Browser - Fixed Version
Install required libraries:
pip install google-genai python-docx openpyxl PyPDF2
"""

import warnings
import os
from pathlib import Path
import json
import tempfile
import hashlib
import threading
import time

# Try to import the newer google.genai package
try:
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        import google.genai as genai
    _USING_NEW_GENAI = True
except Exception:
    try:
        warnings.warn(
            "Support for the `google.generativeai` package has ended. "
            "Please switch to the `google.genai` package as soon as possible.",
            DeprecationWarning
        )
        import google.generativeai as genai
        _USING_NEW_GENAI = False
    except Exception as exc:
        raise ImportError(
            "Neither 'google.genai' nor 'google.generativeai' could be imported. "
            "Please install: pip install google-genai"
        ) from exc


class JsonLRUCache:
    """A tiny JSON-backed LRU cache that keeps up to `max_entries` items.

    Stored as: { key: {"value": <str>, "ts": <float>} }
    """
    def __init__(self, path=None, max_entries=10):
        self.path = path or os.path.join(os.path.expanduser('~'), '.filebrowser_api_cache.json')
        self.max_entries = max_entries
        self._lock = threading.Lock()
        self._ensure_file()

    def _ensure_file(self):
        if not os.path.exists(self.path):
            try:
                with open(self.path, 'w', encoding='utf-8') as fh:
                    json.dump({}, fh)
            except Exception:
                pass

    def _load(self):
        try:
            with open(self.path, 'r', encoding='utf-8') as fh:
                return json.load(fh)
        except Exception:
            return {}

    def _save(self, data):
        # atomic write
        dirn = os.path.dirname(self.path) or '.'
        fd, tmp = tempfile.mkstemp(dir=dirn)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        finally:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass

    def get(self, key, max_age=None):
        with self._lock:
            data = self._load()
            item = data.get(key)
            if not item:
                return None
            ts = item.get('ts', 0)
            if max_age is not None and (time.time() - ts) > max_age:
                return None
            return item.get('value')

    def set(self, key, value):
        with self._lock:
            data = self._load()
            now = time.time()
            data[key] = {'value': value, 'ts': now}
            # keep latest max_entries
            items = sorted(data.items(), key=lambda kv: kv[1].get('ts', 0), reverse=True)[:self.max_entries]
            data = {k: v for k, v in items}
            self._save(data)

    def clear(self):
        with self._lock:
            self._save({})

    def stats(self):
        with self._lock:
            data = self._load()
            return {'entries': len(data), 'path': self.path}


def make_cache_key(model_name, prompt):
    s = f"{model_name}::{prompt}"
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


class GeminiAI:
    def __init__(self, api_key):
        """Initialize Gemini AI with API key."""
        if not api_key:
            raise ValueError("API key is required")

        self.api_key = api_key
        self.chat_session = None
        # JSON-based LRU cache for API responses (small, user-visible file)
        try:
            self._cache = JsonLRUCache()
        except Exception:
            self._cache = None
        self._genai_pkg = genai
        self._using_new_genai = _USING_NEW_GENAI
        
        # Use gemini-2.5-flash as default
        self.model_name = 'gemini-2.5-flash'
        
        # Configure the library
        self.model = None
        self.model_ok = False
        
        try:
            if hasattr(self._genai_pkg, 'configure'):
                self._genai_pkg.configure(api_key=api_key)
                # Try to create the model
                if hasattr(self._genai_pkg, 'GenerativeModel'):
                    self.model = self._genai_pkg.GenerativeModel(self.model_name)
                    self.model_ok = True
        except Exception as e:
            # Model initialization failed, will fall back to REST API
            print(f"Model init warning: {e}")
            self.model = None
            self.model_ok = False

    def is_ready(self):
        """Return True if ready to generate (either via model or REST API)."""
        # We're always ready if we have an API key (can use REST)
        return bool(self.api_key)

    def validate_api(self):
        """Validate the API key."""
        result = {'ok': False, 'models': [], 'error': None}

        # Short-lived cache check (1 hour)
        try:
            if getattr(self, '_cache', None):
                cached = self._cache.get('validate_api_models', max_age=3600)
                if cached:
                    return {'ok': True, 'models': json.loads(cached), 'error': None}
        except Exception:
            pass

        try:
            import requests
            url = f"https://generativelanguage.googleapis.com/v1beta/models?key={self.api_key}"
            r = requests.get(url, timeout=10)
            r.raise_for_status()
            doc = r.json()
            
            models = doc.get('models', [])
            for m in models:
                if isinstance(m, dict):
                    name = m.get('name', '')
                    # Extract the final segment of resource name
                    if name:
                        model_name = name.split('/')[-1] if '/' in name else name
                        result['models'].append(model_name)
            
            result['ok'] = len(result['models']) > 0

            # Cache the models list for quick reuse
            try:
                if getattr(self, '_cache', None) and result['models']:
                    self._cache.set('validate_api_models', json.dumps(result['models']))
            except Exception:
                pass

            return result

        except Exception as e:
            result['error'] = f"API validation failed: {str(e)}"
            return result

    def _rest_generate(self, prompt, timeout=30):
        """Generate text using REST API directly."""
        try:
            import requests
            
            # Correct endpoint format for generateContent
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:generateContent?key={self.api_key}"
            
            # Correct payload structure for Gemini API
            payload = {
                "contents": [{
                    "parts": [{
                        "text": prompt
                    }]
                }],
                "generationConfig": {
                    "temperature": 0.7,
                    "maxOutputTokens": 8192,
                }
            }
            
            response = requests.post(url, json=payload, timeout=timeout)
            response.raise_for_status()
            
            data = response.json()
            
            # Extract text from response
            if 'candidates' in data and len(data['candidates']) > 0:
                candidate = data['candidates'][0]
                if 'content' in candidate and 'parts' in candidate['content']:
                    parts = candidate['content']['parts']
                    if len(parts) > 0 and 'text' in parts[0]:
                        return parts[0]['text']
            
            return "No response generated"
            
        except requests.exceptions.RequestException as e:
            error_msg = str(e)
            if hasattr(e, 'response') and e.response is not None:
                try:
                    error_detail = e.response.json()
                    if 'error' in error_detail:
                        error_msg = f"{error_detail['error'].get('message', error_msg)}"
                except:
                    pass
            raise RuntimeError(f"API request failed: {error_msg}")
        except Exception as e:
            raise RuntimeError(f"REST generation failed: {str(e)}")

    def _model_generate(self, prompt):
        """Generate text using available methods. Uses JSON cache (24h TTL) when available."""
        if not prompt:
            return ''

        key = make_cache_key(self.model_name, prompt)
        try:
            if getattr(self, '_cache', None):
                cached = self._cache.get(key, max_age=24 * 3600)
                if cached:
                    return cached
        except Exception:
            pass

        # Method 1: Try using the model object if available
        if self.model is not None and self.model_ok:
            try:
                if hasattr(self.model, 'generate_content'):
                    response = self.model.generate_content(prompt)
                    text = None
                    if hasattr(response, 'text'):
                        text = response.text
                    # Handle blocked responses
                    if not text and hasattr(response, 'candidates') and len(response.candidates) > 0:
                        candidate = response.candidates[0]
                        if hasattr(candidate, 'content') and hasattr(candidate.content, 'parts'):
                            if len(candidate.content.parts) > 0:
                                text = candidate.content.parts[0].text
                    if text:
                        try:
                            if getattr(self, '_cache', None):
                                self._cache.set(key, text)
                        except Exception:
                            pass
                        return text
            except Exception as e:
                print(f"Model generate failed, falling back to REST: {e}")

        # Method 2: Use REST API as fallback
        text = self._rest_generate(prompt)
        try:
            if text and getattr(self, '_cache', None):
                self._cache.set(key, text)
        except Exception:
            pass
        return text

    def extract_file_content(self, file_path, max_chars=50000):
        """Extract content from various file types."""
        ext = os.path.splitext(file_path)[1].lower()
        
        try:
            if ext in ['.txt', '.md', '.py', '.js', '.json', '.xml', '.html', '.css', '.java', '.cpp', '.c', '.h']:
                return self._read_text_file(file_path, max_chars)
            elif ext == '.pdf':
                return self._read_pdf(file_path, max_chars)
            elif ext in ['.docx', '.doc']:
                return self._read_docx(file_path, max_chars)
            elif ext in ['.xlsx', '.xls']:
                return self._read_excel(file_path, max_chars)
            else:
                return f"Unsupported file type: {ext}"
        except Exception as e:
            return f"Error reading file: {str(e)}"
    
    def _read_text_file(self, file_path, max_chars):
        """Read plain text files."""
        encodings = ['utf-8', 'latin-1', 'cp1252', 'iso-8859-1']
        
        for encoding in encodings:
            try:
                with open(file_path, 'r', encoding=encoding) as f:
                    content = f.read(max_chars)
                return content
            except (UnicodeDecodeError, LookupError):
                continue
        
        # If all encodings fail, read as binary and decode with errors ignored
        with open(file_path, 'rb') as f:
            content = f.read(max_chars)
        return content.decode('utf-8', errors='ignore')
    
    def _read_pdf(self, file_path, max_chars):
        """Read PDF files."""
        try:
            import PyPDF2
            content = []
            with open(file_path, 'rb') as f:
                pdf_reader = PyPDF2.PdfReader(f)
                num_pages = min(len(pdf_reader.pages), 50)
                
                for page_num in range(num_pages):
                    page = pdf_reader.pages[page_num]
                    text = page.extract_text()
                    content.append(text)
                    
                    if len(''.join(content)) > max_chars:
                        break
            
            result = '\n'.join(content)[:max_chars]
            return result if result.strip() else "PDF content could not be extracted"
        except Exception as e:
            return f"Error reading PDF: {str(e)}"
    
    def _read_docx(self, file_path, max_chars):
        """Read DOCX files."""
        try:
            from docx import Document
            doc = Document(file_path)
            
            content = []
            for para in doc.paragraphs:
                content.append(para.text)
                if len('\n'.join(content)) > max_chars:
                    break
            
            for table in doc.tables:
                for row in table.rows:
                    for cell in row.cells:
                        content.append(cell.text)
                if len('\n'.join(content)) > max_chars:
                    break
            
            result = '\n'.join(content)[:max_chars]
            return result if result.strip() else "No text content found in document"
        except Exception as e:
            return f"Error reading DOCX: {str(e)}"
    
    def _read_excel(self, file_path, max_chars):
        """Read Excel files."""
        try:
            import openpyxl
            wb = openpyxl.load_workbook(file_path, data_only=True)
            
            content = []
            for sheet_name in wb.sheetnames[:5]:
                sheet = wb[sheet_name]
                content.append(f"\n=== Sheet: {sheet_name} ===\n")
                
                for row in sheet.iter_rows(max_row=100, values_only=True):
                    row_text = ' | '.join([str(cell) if cell is not None else '' for cell in row])
                    content.append(row_text)
                    
                    if len('\n'.join(content)) > max_chars:
                        break
                
                if len('\n'.join(content)) > max_chars:
                    break
            
            result = '\n'.join(content)[:max_chars]
            return result if result.strip() else "No data found in Excel file"
        except Exception as e:
            return f"Error reading Excel: {str(e)}"
    
    def generate_summary(self, file_path, file_type='file'):
        """Generate AI summary of file or folder."""
        try:
            if file_type == 'file':
                content = self.extract_file_content(file_path)

                if isinstance(content, str) and (content.startswith("Error") or content.startswith("Unsupported")):
                    return content

                file_name = os.path.basename(file_path)
                file_ext = os.path.splitext(file_path)[1]
                file_size = os.path.getsize(file_path)

                prompt = f"""Analyze this document and provide a comprehensive summary.

File: {file_name}
Type: {file_ext}
Size: {file_size} bytes

Content:
{content[:10000]}

Please provide:
1. A brief overview (2-3 sentences)
2. Key topics and main points
3. Document type/classification
4. Important information or highlights
5. Any notable patterns or insights

Keep the summary concise but informative."""

                return self._model_generate(prompt)

            else:  # folder
                folder_info = self._get_folder_info(file_path)
                
                # Get sample file listing
                sample_files = []
                for root, dirs, files in os.walk(file_path):
                    for file in files[:20]:  # Sample first 20 files
                        rel_path = os.path.relpath(os.path.join(root, file), file_path)
                        sample_files.append(rel_path)
                    if len(sample_files) >= 20:
                        break

                files_list = '\n'.join(f"  - {f}" for f in sample_files[:20])

                prompt = f"""Analyze this folder structure and provide insights.

{folder_info}

Sample files:
{files_list}

Please provide:
1. Brief Overview (2-3 sentences)
2. Main file types and their purposes
3. Suggested organization improvements
4. Notable patterns or project type

Keep the response concise and actionable."""

                return self._model_generate(prompt)
                
        except Exception as e:
            raise RuntimeError(f"Error generating summary: {str(e)}") from e
    
    def _get_folder_info(self, folder_path, max_depth=3):
        """Get folder structure information."""
        info = [f"Folder: {os.path.basename(folder_path)}\n"]
        
        file_types = {}
        total_files = 0
        total_folders = 0
        
        try:
            for root, dirs, files in os.walk(folder_path):
                depth = root.replace(folder_path, '').count(os.sep)
                if depth > max_depth:
                    continue
                
                total_folders += len(dirs)
                total_files += len(files)
                
                for file in files:
                    ext = os.path.splitext(file)[1].lower()
                    file_types[ext] = file_types.get(ext, 0) + 1
            
            info.append(f"Total folders: {total_folders}")
            info.append(f"Total files: {total_files}\n")
            info.append("File types distribution:")
            
            for ext, count in sorted(file_types.items(), key=lambda x: x[1], reverse=True)[:10]:
                info.append(f"  {ext if ext else 'no extension'}: {count} files")
        
        except Exception as e:
            info.append(f"Error reading folder: {str(e)}")
        
        return '\n'.join(info)
    
    def start_chat(self, file_path, file_type='file'):
        """Start a chat session with context."""
        try:
            if file_type == 'file':
                content = self.extract_file_content(file_path)
                file_name = os.path.basename(file_path)

                context = f"""You are an AI assistant analyzing this file.

File: {file_name}
Content:
{content[:15000]}

Answer questions about this file clearly and concisely."""

            else:  # folder
                folder_info = self._get_folder_info(file_path)
                context = f"""You are an AI assistant analyzing this folder.

{folder_info}

Answer questions about this folder clearly and concisely."""

            # Try to start a proper chat session if model is available
            if self.model is not None and self.model_ok and hasattr(self.model, 'start_chat'):
                try:
                    self.chat_session = self.model.start_chat(history=[])
                    response = self.chat_session.send_message(context)
                    return "Chat session started. Ask me anything!"
                except Exception as e:
                    print(f"Chat start failed, using fallback: {e}")

            # Fallback: create a pseudo-session that uses REST API
            class _PseudoSession:
                def __init__(self, ctx, owner):
                    self._ctx = ctx
                    self._owner = owner
                    self._history = []
                
                def send_message(self, msg):
                    self._history.append(f"User: {msg}")
                    # Keep last 10 exchanges for context
                    recent_history = '\n'.join(self._history[-10:])
                    full_prompt = f"{self._ctx}\n\nConversation history:\n{recent_history}\n\nProvide a helpful response:"
                    response = self._owner._model_generate(full_prompt)
                    self._history.append(f"Assistant: {response}")
                    return response
            
            self.chat_session = _PseudoSession(context, self)
            return "Chat session started. Ask me anything!"
                
        except Exception as e:
            return f"Error starting chat: {str(e)}"
    
    def send_message(self, message):
        """Send a message in the chat session."""
        try:
            if not self.chat_session:
                return "Please start a chat session first."

            response = self.chat_session.send_message(message)

            # Handle different response types
            if isinstance(response, str):
                return response
            if hasattr(response, 'text'):
                return response.text
            if hasattr(response, 'candidates') and len(response.candidates) > 0:
                candidate = response.candidates[0]
                if hasattr(candidate, 'content') and hasattr(candidate.content, 'parts'):
                    if len(candidate.content.parts) > 0:
                        return candidate.content.parts[0].text

            return str(response)

        except Exception as e:
            return f"Error: {str(e)}"
    
    def reset_chat(self):
        """Reset the chat session."""
        self.chat_session = None