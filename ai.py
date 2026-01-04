"""
Gemini AI Module for File Browser
Install required libraries (prefer the new GenAI client):
pip install google-genai python-docx openpyxl PyPDF2

Note: The older `google-generativeai` package is deprecated; please
migrate to `google-genai` as soon as practical.
"""

import warnings

# Prefer the newer `google.genai` package if available, fall back to the
# older `google.generativeai` for backward compatibility. If only the
# deprecated package is present we'll issue a clear DeprecationWarning
# (but the import may also emit its own messages depending on the package).
try:
    # Try the newer package first
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        import google.genai as genai
    _USING_NEW_GENAI = True
except Exception:
    try:
        warnings.warn(
            "Support for the `google.generativeai` package has ended. "
            "Please switch to the `google.genai` package as soon as possible. "
            "See: https://github.com/google-gemini/deprecated-generative-ai-python/blob/main/README.md",
            DeprecationWarning
        )
        import google.generativeai as genai
        _USING_NEW_GENAI = False
    except Exception as exc:
        raise ImportError(
            "Neither 'google.genai' nor 'google.generativeai' could be imported. "
            "Please install the official GenAI client (pip install google-genai)."
        ) from exc

from pathlib import Path
import os

class GeminiAI:
    def __init__(self, api_key):
        """Initialize Gemini AI with API key.

        This class supports both the newer `google.genai` package and the
        legacy `google.generativeai` package (the latter is deprecated).
        We attempt to adapt to the available package and provide helpful
        errors if the environment is misconfigured.
        """
        if not api_key:
            raise ValueError("API key is required")

        self.api_key = api_key
        self.chat_session = None

        # Save a reference to the imported package object (either the new
        # or legacy package); the import logic at module top set the name
        # `genai` and `_USING_NEW_GENAI` already.
        self._genai_pkg = genai
        self._using_new_genai = bool(globals().get('_USING_NEW_GENAI', False))

        # Configure the library if possible.
        try:
            if hasattr(self._genai_pkg, 'configure'):
                # backward-compatible configure API
                self._genai_pkg.configure(api_key=api_key)
            elif hasattr(self._genai_pkg, 'Client'):
                # new-style client constructor (best-effort)
                try:
                    self._genai_client = self._genai_pkg.Client(api_key=api_key)
                except Exception:
                    self._genai_client = None
            else:
                # Last-resort: set environment variable
                os.environ.setdefault('GENAI_API_KEY', api_key)
        except Exception:
            # Non-fatal: we will raise clearer errors at call sites
            pass

        # Initialize a model wrapper if possible (best effort)
        # Default model name (can be overridden)
        self.model_name = 'gemini-2.5-flash'
        self._init_model()

    def _init_model(self):
        """Attempt to initialize a model wrapper in a backward-compatible way.

        Sets `self.model_ok` to indicate whether generation/chat is likely available.
        Also attempts to construct a high-level client object when available.
        """
        self.model = None
        self.model_ok = False
        self._genai_client = getattr(self, '_genai_client', None)

        try:
            # Legacy API (google.generativeai) - model object
            if hasattr(self._genai_pkg, 'GenerativeModel'):
                try:
                    self.model = self._genai_pkg.GenerativeModel(self.model_name)
                except Exception:
                    self.model = None

            # Newer API shape (google.genai.models.TextGenerationModel)
            elif hasattr(self._genai_pkg, 'models') and hasattr(self._genai_pkg.models, 'TextGenerationModel'):
                try:
                    self.model = self._genai_pkg.models.TextGenerationModel.from_pretrained(self.model_name)
                except Exception:
                    self.model = None
            else:
                self.model = None

            # Try to create a high-level client if the package exposes it
            try:
                if self._genai_client is None and hasattr(self._genai_pkg, 'Client'):
                    # Client may accept api_key kwarg or use env var
                    try:
                        # Some versions accept api_key, some require no args
                        self._genai_client = self._genai_pkg.Client(api_key=self.api_key)
                    except TypeError:
                        try:
                            self._genai_client = self._genai_pkg.Client()
                        except Exception:
                            self._genai_client = None
                    except Exception:
                        # Last resort: try env var-based client
                        try:
                            os.environ.setdefault('GENAI_API_KEY', self.api_key)
                            self._genai_client = self._genai_pkg.Client()
                        except Exception:
                            self._genai_client = None
            except Exception:
                self._genai_client = None

            # Set readiness flag if we have either a model object or a client
            self.model_ok = (self.model is not None) or (self._genai_client is not None)
        except Exception:
            self.model = None
            self._genai_client = None
            self.model_ok = False

    def is_ready(self):
        """Return True if a generation-capable model or client was successfully initialized."""
        return bool(getattr(self, 'model_ok', False))

    def _client_generate(self, prompt):
        """Try several common client-based generation call patterns and return text or None."""
        client = getattr(self, '_genai_client', None)
        if client is None:
            return None

        # Common client patterns observed across versions
        # 1) client.generate_text(model=..., prompt=...)
        try:
            if hasattr(client, 'generate_text'):
                try:
                    resp = client.generate_text(model=self.model_name, prompt=prompt)
                except TypeError:
                    resp = client.generate_text(model=self.model_name, input=prompt)
                return self._extract_text_from_response(resp)
        except Exception:
            pass

        # 2) client.text_generation.generate(model=..., prompt=...)
        try:
            tg = getattr(client, 'text_generation', None)
            if tg is not None and hasattr(tg, 'generate'):
                resp = tg.generate(model=self.model_name, prompt=prompt)
                return self._extract_text_from_response(resp)
            if tg is not None and hasattr(tg, 'create'):
                resp = tg.create(model=self.model_name, prompt=prompt)
                return self._extract_text_from_response(resp)
        except Exception:
            pass

        # 3) client.responses.create(model=..., input=...)
        try:
            responses = getattr(client, 'responses', None)
            if responses is not None and hasattr(responses, 'create'):
                try:
                    resp = responses.create(model=self.model_name, input=prompt)
                except TypeError:
                    resp = responses.create(model=self.model_name, input={'text': prompt})
                return self._extract_text_from_response(resp)
        except Exception:
            pass

        # 4) client.predict(...) common in some wrappers
        try:
            if hasattr(client, 'predict'):
                try:
                    resp = client.predict(model=self.model_name, input=prompt)
                except TypeError:
                    resp = client.predict(model=self.model_name, prompt=prompt)
                return self._extract_text_from_response(resp)
        except Exception:
            pass

        return None

    def validate_api(self):
        """Validate the API key and return a dict: {ok: bool, models: [names], error: str}

        This is a light-weight check. Prefer client-level listing if available; else use REST models list.
        """
        result = {'ok': False, 'models': [], 'error': None}

        # Try client list if available
        try:
            client = getattr(self, '_genai_client', None)
            if client is not None:
                # Try common client listing patterns
                try:
                    if hasattr(client, 'list_models'):
                        resp = client.list_models()
                        # resp might be an iterable of objects or dict
                        for m in getattr(resp, 'models', getattr(resp, 'data', resp)):
                            name = getattr(m, 'name', None) or (m.get('name') if isinstance(m, dict) else None)
                            if name:
                                result['models'].append(name)
                    elif hasattr(client, 'models') and hasattr(client.models, 'list'):
                        resp = client.models.list()
                        for m in getattr(resp, 'models', getattr(resp, 'data', resp)):
                            name = getattr(m, 'name', None) or (m.get('name') if isinstance(m, dict) else None)
                            if name:
                                result['models'].append(name)
                    if result['models']:
                        result['ok'] = True
                        return result
                except Exception as e:
                    # Continue to REST fallback
                    result['error'] = f"Client model listing failed: {str(e)}"
        except Exception:
            pass

        # REST fallback
        if self.api_key:
            try:
                try:
                    import requests
                    r = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={self.api_key}", timeout=10)
                    r.raise_for_status()
                    doc = r.json()
                except Exception:
                    # urllib fallback
                    import json as _json
                    from urllib import request as _request
                    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={self.api_key}"
                    req = _request.Request(url)
                    with _request.urlopen(req, timeout=10) as fh:
                        doc = _json.loads(fh.read().decode('utf-8'))

                models = doc.get('models', []) if isinstance(doc, dict) else []
                for m in models:
                    if isinstance(m, dict):
                        result['models'].append(m.get('name'))
                    else:
                        result['models'].append(getattr(m, 'name', str(m)))
                result['ok'] = True if result['models'] else False
                return result
            except Exception as e:
                result['error'] = f"REST models list failed: {str(e)}"
                return result

        result['error'] = 'No API key set for REST validation'
        return result

    def _model_generate(self, prompt):
        """Generate text using the available model/package.

        This method tries multiple strategies to remain compatible with
        different client versions.
        """
        if not prompt:
            return ''

        # Preferred: model object with a compatible API
        try:
            if self.model is not None:
                if hasattr(self.model, 'generate_content'):
                    resp = self.model.generate_content(prompt)
                    return getattr(resp, 'text', str(resp))
                if hasattr(self.model, 'generate_text'):
                    resp = self.model.generate_text(prompt)
                    return getattr(resp, 'text', str(resp))

            # Fallback: use client if available (try several common shapes)
            client = getattr(self, '_genai_client', None)
            if client is not None:
                # Try common client methods
                # 1) client.generate_text(model=..., prompt=...)
                try:
                    if hasattr(client, 'generate_text'):
                        try:
                            resp = client.generate_text(model=self.model_name, prompt=prompt)
                        except TypeError:
                            resp = client.generate_text(model=self.model_name, input=prompt)
                        return self._extract_text_from_response(resp)
                except Exception:
                    pass

                # 2) client.text_generation.generate(...) or client.text_generation.create(...)
                try:
                    tg = getattr(client, 'text_generation', None)
                    if tg is not None and hasattr(tg, 'generate'):
                        resp = tg.generate(model=self.model_name, prompt=prompt)
                        return self._extract_text_from_response(resp)
                    if tg is not None and hasattr(tg, 'create'):
                        resp = tg.create(model=self.model_name, prompt=prompt)
                        return self._extract_text_from_response(resp)
                except Exception:
                    pass

            # 3) package-level helper
            if hasattr(self._genai_pkg, 'generate_text'):
                try:
                    resp = self._genai_pkg.generate_text(model=self.model_name, prompt=prompt)
                    return self._extract_text_from_response(resp)
                except Exception:
                    pass

            # 3b) Attempt using common client helper wrappers (centralized)
            try:
                text = self._client_generate(prompt)
                if text:
                    return text
            except Exception:
                pass

            # 4) REST fallback using the Generative Language endpoint
            if self.api_key:
                rest_errors = []
                try:
                    try:
                        import requests
                    except Exception:
                        requests = None

                    # Use a small, prioritized set of endpoints/payloads to avoid long blocking loops
                    timeout_sec = 8
                    max_attempts = 12
                    attempts = 0

                    per_model_endpoints = ['generateText', 'generate', 'generateContent']
                    global_endpoints = ['generate']

                    payload_variants = [
                        {"prompt": {"text": prompt}},
                        {"input": {"text": prompt}},
                        {"instances": [{"content": {"text": prompt}}]},
                        {"prompt": {"messages": [{"content": prompt, "author": "user"}]}}
                    ]

                    # Helper to POST JSON (tries requests then urllib), uses configured timeout
                    def _post_json(url, payload):
                        if requests:
                            r = requests.post(url, json=payload, timeout=timeout_sec)
                            try:
                                r.raise_for_status()
                            except Exception as e:
                                resp_text = getattr(r, 'text', None)
                                raise RuntimeError(f"HTTP {r.status_code} Error: {resp_text}") from e
                            try:
                                return r.json()
                            except Exception:
                                return r.text
                        else:
                            import json as _json
                            from urllib import request as _request
                            req = _request.Request(url, data=_json.dumps(payload).encode('utf-8'), headers={'Content-Type': 'application/json'})
                            with _request.urlopen(req, timeout=timeout_sec) as fh:
                                body = fh.read().decode('utf-8')
                                try:
                                    return _json.loads(body)
                                except Exception:
                                    return body

                    # Try endpoints that include the model in the path (limited attempts).
                    # Some model names returned by the API already include the resource prefix ("models/...")
                    # so normalize to a proper path to avoid double "models/models/..." which causes 404s.
                    model_path = self.model_name if str(self.model_name).startswith('models/') else f"models/{self.model_name}"

                    for ep in per_model_endpoints:
                        url = f"https://generativelanguage.googleapis.com/v1beta/{model_path}:{ep}?key={self.api_key}"
                        for payload in payload_variants:
                            if attempts >= max_attempts:
                                rest_errors.append("Max REST attempts reached")
                                break
                            attempts += 1
                            try:
                                resp_json = _post_json(url, payload)
                                text = self._extract_text_from_response(resp_json)
                                if text and text.strip():
                                    return text
                                else:
                                    rest_errors.append(f"{url} returned no textual output")
                            except Exception as e:
                                rest_errors.append(f"{url} with payload keys {list(payload.keys())} -> {repr(e)}")
                        if attempts >= max_attempts:
                            break

                    # Try global endpoints where model is specified in the body (limited attempts).
                    # When sending model in the request body, ensure it uses the full resource name (models/...).
                    full_model_name = self.model_name if str(self.model_name).startswith('models/') else f"models/{self.model_name}"
                    for ep in global_endpoints:
                        if attempts >= max_attempts:
                            rest_errors.append("Max REST attempts reached")
                            break
                        url = f"https://generativelanguage.googleapis.com/v1beta/models:{ep}?key={self.api_key}"
                        for payload in payload_variants:
                            if attempts >= max_attempts:
                                rest_errors.append("Max REST attempts reached")
                                break
                            attempts += 1
                            if 'model' not in payload:
                                payload = dict(payload, model=full_model_name)
                            else:
                                # ensure model field is a full resource name
                                if isinstance(payload.get('model'), str) and not payload['model'].startswith('models/'):
                                    payload['model'] = f"models/{payload['model']}"
                            try:
                                resp_json = _post_json(url, payload)
                                text = self._extract_text_from_response(resp_json)
                                if text and text.strip():
                                    return text
                                else:
                                    rest_errors.append(f"{url} returned no textual output")
                            except Exception as e:
                                rest_errors.append(f"{url} with payload keys {list(payload.keys())} -> {repr(e)}")

                    # If we tried but nothing worked, collect errors and raise for diagnostics
                    if rest_errors:
                        raise RuntimeError("REST fallback failed:\n" + "\n".join(rest_errors))
                except Exception as e:
                    # Append to sequence of failures to help caller diagnose
                    raise RuntimeError(f"REST fallback failed: {str(e)}") from e

            # If all else fails, raise a helpful error
            raise RuntimeError("Could not generate text: model API not found. Ensure you have a recent 'google-genai' package installed.")
        except Exception as e:
            # Re-raise to caller for clearer handling upstream
            raise

    
    def extract_file_content(self, file_path, max_chars=50000):
        """Extract content from various file types"""
        ext = os.path.splitext(file_path)[1].lower()
        
        try:
            if ext in ['.txt', '.md', '.py', '.js', '.json', '.xml', '.html', '.css']:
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
        """Read plain text files"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read(max_chars)
            return content
        except UnicodeDecodeError:
            # Try with different encoding
            with open(file_path, 'r', encoding='latin-1') as f:
                content = f.read(max_chars)
            return content
    
    def _read_pdf(self, file_path, max_chars):
        """Read PDF files"""
        try:
            import PyPDF2
            content = []
            with open(file_path, 'rb') as f:
                pdf_reader = PyPDF2.PdfReader(f)
                num_pages = min(len(pdf_reader.pages), 50)  # Limit to 50 pages
                
                for page_num in range(num_pages):
                    page = pdf_reader.pages[page_num]
                    text = page.extract_text()
                    content.append(text)
                    
                    # Check if we've exceeded max_chars
                    if len(''.join(content)) > max_chars:
                        break
            
            result = '\n'.join(content)[:max_chars]
            return result if result.strip() else "PDF content could not be extracted"
        
        except Exception as e:
            return f"Error reading PDF: {str(e)}"
    
    def _read_docx(self, file_path, max_chars):
        """Read DOCX files"""
        try:
            from docx import Document
            doc = Document(file_path)
            
            content = []
            for para in doc.paragraphs:
                content.append(para.text)
                if len('\n'.join(content)) > max_chars:
                    break
            
            # Also read tables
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
        """Read Excel files"""
        try:
            import openpyxl
            wb = openpyxl.load_workbook(file_path, data_only=True)
            
            content = []
            for sheet_name in wb.sheetnames[:5]:  # Limit to 5 sheets
                sheet = wb[sheet_name]
                content.append(f"\n=== Sheet: {sheet_name} ===\n")
                
                # Read up to 100 rows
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
        """Generate AI summary of file or folder (uses compatibility wrapper)."""
        try:
            if file_type == 'file':
                # Extract file content
                content = self.extract_file_content(file_path)

                if isinstance(content, str) and (content.startswith("Error") or content.startswith("Unsupported")):
                    return content

                # Get file info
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

                # Use compatibility method
                return self._model_generate(prompt)

            else:  # folder
                # Get folder structure
                folder_info = self._get_folder_info(file_path)

                # Sample a limited number of text files to include snippets for analysis
                sample_limit = 20
                text_files = []
                for root, dirs, files in os.walk(file_path):
                    for fname in files:
                        ext = os.path.splitext(fname)[1].lower()
                        if ext in ['.txt', '.md', '.py', '.js', '.json', '.xml', '.html', '.csv', '.docx', '.pdf', '.xlsx']:
                            text_files.append(os.path.join(root, fname))
                            if len(text_files) >= sample_limit:
                                break
                    if len(text_files) >= sample_limit:
                        break

                samples = []
                for tf in text_files:
                    try:
                        content = self.extract_file_content(tf, max_chars=2000)
                        samples.append({'path': os.path.relpath(tf, file_path), 'snippet': content[:1000]})
                    except Exception:
                        continue

                sample_text_block = '\n\n'.join([f"--- {s['path']} ---\n{s['snippet']}" for s in samples])

                prompt = f"""You are analyzing a folder and sample documents. First, here's folder metadata:

{folder_info}

Now consider the following sample files and snippets (up to {len(samples)} samples):

{sample_text_block}

Please provide a structured analysis with these sections:
1) Brief Overview (2-3 sentences) summarizing what this folder contains
2) Main Topics / Key Themes across the files (bulleted)
3) File-type distribution summary (short)
4) Important Dates and People mentioned (list files where they appear)
5) Notable patterns or anomalies
6) Suggested concise folder name options (3 short names)
7) Recommendations for which files to archive or inspect further (criteria-based)

Keep the response concise and structured with clear section headers."""

                return self._model_generate(prompt)
        except Exception as e:
            # Raise to allow caller to distinguish between a valid summary and an error
            raise RuntimeError(f"Error generating summary: {str(e)}") from e
    
    def _get_folder_info(self, folder_path, max_depth=3):
        """Get folder structure information"""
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
            
            for ext, count in sorted(file_types.items(), key=lambda x: x[1], reverse=True):
                info.append(f"  {ext if ext else 'no extension'}: {count} files")
        
        except Exception as e:
            info.append(f"Error reading folder: {str(e)}")
        
        return '\n'.join(info)
    
    def start_chat(self, file_path, file_type='file'):
        """Start a chat session with context (compat wrapper)."""
        try:
            if file_type == 'file':
                content = self.extract_file_content(file_path)
                file_name = os.path.basename(file_path)

                context = f"""You are an AI assistant helping analyze a file.

File: {file_name}
Content:
{content[:15000]}

Answer questions about this file clearly and concisely. If the user asks about something not in the file, let them know."""

            else:  # folder
                folder_info = self._get_folder_info(file_path)

                context = f"""You are an AI assistant helping analyze a folder structure.

{folder_info}

Answer questions about this folder, its organization, and contents clearly and concisely."""

            # Try to start a chat session in several possible APIs
            session = None
            try:
                if self.model is not None and hasattr(self.model, 'start_chat'):
                    session = self.model.start_chat(history=[])
                    session.send_message(context)
                elif hasattr(self._genai_pkg, 'chat') and hasattr(self._genai_pkg.chat, 'start'):
                    session = self._genai_pkg.chat.start()
                    # try send in common shapes
                    if hasattr(session, 'send_message'):
                        session.send_message(context)
                    elif hasattr(session, 'send'):
                        session.send(context)
                else:
                    # Last resort: generate a short summary and keep it as the 'context'
                    # so subsequent questions can be answered by a normal generation call
                    summary = self._model_generate(context[:8000])
                    # create a pseudo-session that just stores context and responds via generate
                    class _PseudoSession:
                        def __init__(self, ctx, owner):
                            self._ctx = ctx
                            self._owner = owner
                        def send_message(self, msg):
                            prompt = self._ctx + "\n\nUser: " + msg
                            return self._owner._model_generate(prompt)
                    session = _PseudoSession(summary, self)

                self.chat_session = session
                return "Chat session started. Ask me anything about this file/folder!"
            except Exception as e:
                return f"Error starting chat: {str(e)}"
        except Exception as e:
            return f"Error starting chat: {str(e)}"
    
    def send_message(self, message):
        """Send a message in the chat session

        This method is resilient to different session response shapes (strings,
        objects with .text, or objects with candidate lists).
        """
        try:
            if not self.chat_session:
                return "Please start a chat session first by selecting a file or folder."

            response = self.chat_session.send_message(message)

            # Normalize response to string
            if isinstance(response, str):
                return response
            if hasattr(response, 'text'):
                return response.text
            if hasattr(response, 'content'):
                return response.content
            if hasattr(response, 'candidates') and len(response.candidates) > 0:
                cand = response.candidates[0]
                return getattr(cand, 'output', getattr(cand, 'content', str(cand)))

            # If response is a raw dict (e.g. from REST fallback), try to extract
            if isinstance(response, dict):
                return self._extract_text_from_response(response)

            return str(response)

        except Exception as e:
            return f"Error sending message: {str(e)}"
    
    def reset_chat(self):
        """Reset the chat session"""
        self.chat_session = None

    def _extract_text_from_response(self, resp):
        """Helper to normalize different response shapes into a string."""
        try:
            # If it's an object with .text
            if hasattr(resp, 'text'):
                return resp.text
            # If it's an object with .output or .candidates
            if hasattr(resp, 'candidates') and len(resp.candidates) > 0:
                cand = resp.candidates[0]
                return getattr(cand, 'output', getattr(cand, 'content', str(cand)))

            # Dict-like shapes (REST)
            if isinstance(resp, dict):
                # candidates or outputs
                if 'candidates' in resp and isinstance(resp['candidates'], list) and len(resp['candidates']) > 0:
                    c = resp['candidates'][0]
                    if isinstance(c, dict):
                        return c.get('output', c.get('content', str(c)))
                    return str(c)
                # new generativelanguage responses may have 'output' or 'content'
                if 'output' in resp:
                    return resp['output']
                if 'content' in resp:
                    return resp['content']
                # nested if model text is under 'candidates' -> 'output'
                for k in ['response', 'result', 'data']:
                    if k in resp and isinstance(resp[k], dict):
                        return self._extract_text_from_response(resp[k])

            # Fallback: string representation
            return str(resp)
        except Exception:
            return str(resp)


# Example usage in your main app:
"""
# In FileBrowserApp class:

def generate_ai_summary(self):
    if not self.api_key:
        messagebox.showwarning("API Key Required", "Please set your Gemini API key in Settings.")
        return
    
    selected = self.tree.selection()
    if not selected:
        messagebox.showwarning("No Selection", "Please select a file or folder")
        return
    
    item_id = selected[0]
    values = self.tree.item(item_id)['values']
    file_path = values[0]
    
    # Show loading message
    self.update_text_widget(self.ai_summary_text, "🔄 Generating AI summary...\n\nPlease wait...")
    self.root.update()
    
    # Generate summary in background thread
    def generate():
        try:
            ai = GeminiAI(self.api_key)
            file_type = 'file' if os.path.isfile(file_path) else 'folder'
            summary = ai.generate_summary(file_path, file_type)
            
            # Update UI in main thread
            self.root.after(0, lambda: self.update_text_widget(self.ai_summary_text, summary))
        except Exception as e:
            error_msg = f"Error: {str(e)}\n\nPlease check your API key and internet connection."
            self.root.after(0, lambda: self.update_text_widget(self.ai_summary_text, error_msg))
    
    import threading
    thread = threading.Thread(target=generate)
    thread.daemon = True
    thread.start()

def send_chat_message(self):
    if not self.api_key:
        messagebox.showwarning("API Key Required", "Please set your Gemini API key in Settings.")
        return
    
    message = self.chat_input.get().strip()
    if not message:
        return
    
    selected = self.tree.selection()
    if not selected:
        messagebox.showwarning("No Selection", "Please select a file or folder first")
        return
    
    self.chat_input.delete(0, 'end')
    
    # Add user message to chat
    current_text = self.chat_text.get('1.0', 'end').strip()
    if current_text == "Chat with AI about the selected file or folder...\n\nType your question below.":
        current_text = ""
    
    new_text = f"{current_text}\n\n{'='*50}\n🧑 You: {message}\n\n"
    self.update_text_widget(self.chat_text, new_text + "🤖 AI: Thinking...")
    self.root.update()
    
    # Get response in background
    def get_response():
        try:
            if not hasattr(self, 'gemini_ai') or self.gemini_ai is None:
                self.gemini_ai = GeminiAI(self.api_key)
                item_id = selected[0]
                values = self.tree.item(item_id)['values']
                file_path = values[0]
                file_type = 'file' if os.path.isfile(file_path) else 'folder'
                self.gemini_ai.start_chat(file_path, file_type)
            
            response = self.gemini_ai.send_message(message)
            final_text = f"{current_text}\n\n{'='*50}\n🧑 You: {message}\n\n🤖 AI: {response}\n"
            
            self.root.after(0, lambda: self.update_text_widget(self.chat_text, final_text))
            # Auto-scroll to bottom
            self.root.after(0, lambda: self.chat_text.see('end'))
        except Exception as e:
            error_text = f"{current_text}\n\n{'='*50}\n🧑 You: {message}\n\n🤖 AI: Error: {str(e)}\n"
            self.root.after(0, lambda: self.update_text_widget(self.chat_text, error_text))
    
    import threading
    thread = threading.Thread(target=get_response)
    thread.daemon = True
    thread.start()
"""