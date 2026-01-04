import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import os
import json
from pathlib import Path
from datetime import datetime
import threading
import hashlib
import traceback
import difflib

class FileBrowserApp:
    def __init__(self, root):
        self.root = root
        self.root.title("File Browser")
        self.root.geometry("900x650")
        self.root.configure(bg='#f0f0f0')
        self.gemini_ai = None
        self.current_selected_path = None  # Track currently selected file/folder
        
        # Store the folder path
        self.folder_path = ""
        
        # Config file path
        self.config_file = os.path.join(os.path.expanduser("~"), ".filebrowser_config.json")
        
        # Load config
        self.load_config()
        # In-memory cache for file contents (path -> {'content','hash'})
        self.content_cache = {}
        
        # Show page 1 initially
        self.show_page1()


    
    def load_config(self):
        """Load configuration from file"""
        try:
            if os.path.exists(self.config_file):
                with open(self.config_file, 'r') as f:
                    config = json.load(f)
                    self.recent_folders = config.get('recent_folders', [])
                    self.api_key = config.get('api_key', '')
                    self.summary_cache = config.get('summary_cache', {})

            else:
                self.recent_folders = []
                self.api_key = ''
                self.summary_cache = {}
        except Exception:
            # Fall back to defaults
            self.recent_folders = []
            self.api_key = ''
            self.summary_cache = {}

    def save_config(self):
        """Save configuration to file"""
        try:
            config = {
                'recent_folders': self.recent_folders[:10],
                'api_key': self.api_key,
                'summary_cache': self.summary_cache,

            }
            with open(self.config_file, 'w') as f:
                json.dump(config, f, indent=2)
        except Exception as e:
            print(f"Error saving config: {e}")

    def get_file_hash(self, file_path):
        """Generate hash for file/folder to detect changes"""
        try:
            if os.path.isfile(file_path):
                # For files, use modification time + size
                stat_info = os.stat(file_path)
                hash_string = f"{file_path}_{stat_info.st_mtime}_{stat_info.st_size}"
            else:
                # For folders, use modification time + file count
                stat_info = os.stat(file_path)
                file_count = sum(1 for _ in os.listdir(file_path))
                hash_string = f"{file_path}_{stat_info.st_mtime}_{file_count}"
            
            return hashlib.md5(hash_string.encode()).hexdigest()
        except:
            return None
    
    def get_cached_summary(self, file_path):
        """Get cached summary if available and still valid"""
        if file_path in self.summary_cache:
            cached = self.summary_cache[file_path]
            current_hash = self.get_file_hash(file_path)
            
            if current_hash and cached.get('hash') == current_hash:
                return cached.get('summary')
        
        return None
    
    def save_summary_to_cache(self, file_path, summary):
        """Save summary to cache (avoid saving obvious error messages)."""
        # Avoid caching error messages
        try:
            if isinstance(summary, str):
                s = summary.strip().lower()
                if s.startswith('error') or 'error generating' in s or 'could not generate' in s or s.startswith('❌'):
                    return
        except Exception:
            pass

        file_hash = self.get_file_hash(file_path)
        if file_hash:
            self.summary_cache[file_path] = {
                'summary': summary,
                'hash': file_hash,
                'timestamp': datetime.now().isoformat()
            }
            self.save_config()
    
    def add_to_recent(self, path):
        """Add folder to recent list"""
        if path in self.recent_folders:
            self.recent_folders.remove(path)
        self.recent_folders.insert(0, path)
        self.recent_folders = self.recent_folders[:10]
        self.save_config()
    
    def show_recent_menu(self, event=None):
        """Show recent folders menu"""
        menu = tk.Menu(self.root, tearoff=0, font=('Segoe UI', 9))
        
        if not self.recent_folders:
            menu.add_command(label="No recent folders", state='disabled')
        else:
            for path in self.recent_folders:
                if os.path.exists(path):
                    display_path = path if len(path) < 60 else "..." + path[-57:]
                    menu.add_command(
                        label=display_path,
                        command=lambda p=path: self.load_recent_folder(p)
                    )
                    
        menu.add_separator()
        menu.add_command(label="Clear Recent", command=self.clear_recent)
        
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
    
    def load_recent_folder(self, path):
        """Load a folder from recent list"""
        if os.path.exists(path) and os.path.isdir(path):
            self.folder_path = path
            self.show_page2()
        else:
            messagebox.showerror("Error", "Folder no longer exists")
            self.recent_folders.remove(path)
            self.save_config()
    
    def clear_recent(self):
        """Clear recent folders list"""
        if messagebox.askyesno("Clear Recent", "Clear all recent folders?"):
            self.recent_folders = []
            self.save_config()
    
    def show_settings_modal(self):
        """Show settings modal dialog"""
        modal = tk.Toplevel(self.root)
        modal.title("Settings")
        modal.geometry("500x400")
        modal.configure(bg='#f0f0f0')
        modal.transient(self.root)
        modal.grab_set()
        
        modal.update_idletasks()
        x = (modal.winfo_screenwidth() // 2) - (modal.winfo_width() // 2)
        y = (modal.winfo_screenheight() // 2) - (modal.winfo_height() // 2)
        modal.geometry(f"+{x}+{y}")
        
        content = tk.Frame(modal, bg='#f0f0f0')
        content.pack(fill='both', expand=True, padx=20, pady=20)
        
        title = tk.Label(content, text="Gemini API Settings", 
                        font=('Segoe UI', 16, 'bold'), bg='#f0f0f0', fg='#333')
        title.pack(pady=(0, 10))

        # --- API key input ---
        key_frame = tk.Frame(content, bg='#f0f0f0')
        key_frame.pack(fill='x', pady=(6, 6))
        tk.Label(key_frame, text='Gemini API Key', bg='#f0f0f0').pack(anchor='w')

        # Entry widget (masked by default)
        self.key_entry = tk.Entry(key_frame, width=48)
        if getattr(self, 'api_key', None):
            # populate existing key (masked)
            self.key_entry.insert(0, self.api_key)
            self.key_entry.config(show='*')
        self.key_entry_widget = self.key_entry
        self.key_entry.pack(side='left', pady=6, padx=(0,8))

        # Show/Hide key button
        self.show_key_btn = tk.Button(key_frame, text='Show Key', command=self.toggle_key_visibility)
        self.show_key_btn.pack(side='left')

        # --- Action buttons ---
        btn_frame = tk.Frame(content, bg='#f0f0f0')
        btn_frame.pack(fill='x', pady=(12,0))

        save_btn = tk.Button(btn_frame, text='Save', bg='#0078d4', fg='white', relief='flat', command=lambda m=modal: self.save_api_key(m))
        save_btn.pack(side='left', padx=(0,6))

        validate_btn = tk.Button(btn_frame, text='Validate', command=lambda m=modal: self.validate_api_connection(m))
        validate_btn.pack(side='left', padx=(0,6))

        delete_btn = tk.Button(btn_frame, text='Delete Key', command=lambda m=modal: self.delete_api_key(m))
        delete_btn.pack(side='left', padx=(0,6))

        close_btn = tk.Button(btn_frame, text='Close', command=modal.destroy)
        close_btn.pack(side='right')

        # Help text
        help_lbl = tk.Label(content, text='Tip: Use the Validate button to check your key without saving.', font=('Segoe UI', 9), bg='#f0f0f0', fg='#666')
        help_lbl.pack(anchor='w', pady=(8,0))

    def show_use_cases_modal(self):
        """Show on-startup modal explaining best use cases and collect suggestions."""
        modal = tk.Toplevel(self.root)
        modal.title("Best Use Cases for Gemini API")
        modal.geometry("700x520")
        modal.configure(bg='#f8f8f8')
        modal.transient(self.root)
        modal.grab_set()

        # Center modal
        modal.update_idletasks()
        x = (modal.winfo_screenwidth() // 2) - (modal.winfo_width() // 2)
        y = (modal.winfo_screenheight() // 2) - (modal.winfo_height() // 2)
        modal.geometry(f"+{x}+{y}")

        header = tk.Frame(modal, bg='#ffffff')
        header.pack(fill='x')
        htitle = tk.Label(header, text="Best Use Cases for Gemini API", font=('Segoe UI', 16, 'bold'), bg='#ffffff')
        htitle.pack(padx=15, pady=12)

        # Notebook with five tabs
        nb = ttk.Notebook(modal)
        nb.pack(fill='both', expand=True, padx=12, pady=(6, 0))

        tabs = [
            ("Smart Folder Summary ⭐",
             "Analyzes all text files in a folder\nCreates a brief overview of what the folder contains\nCaches summaries locally (only regenerates if files change)\nUse case: Quickly understand what's in old project folders without opening everything"),
            ("Document Q&A 🎯",
             "Select a file → Ask questions about its content\nExamples: \"What are the key points in this document?\"\n\"Find mentions of budget in these files\"\nUse case: Search through meeting notes, reports, or documentation"),
            ("Multi-File Search & Analysis 🔍",
             "Find all files mentioning Project X\nCompare two documents\nWhat's the status across all weekly reports?\nUse case: Cross-reference information across multiple files"),
            ("Content Extraction 📋",
             "Extract tables from PDFs/Excel\nPull out action items from meeting notes\nList all dates/deadlines mentioned\nUse case: Quick data extraction without manual reading"),
            ("File Organization Suggestions 📁",
             "Suggest better folder names based on content\nRecommend which files could be archived\nFind duplicate or similar content\nUse case: Clean up messy document folders")
        ]

        for title, body in tabs:
            frame = tk.Frame(nb, bg='white')
            txt = tk.Text(frame, wrap='word', bg='white', bd=0, font=('Segoe UI', 10))
            txt.insert('1.0', body)
            txt.config(state='disabled')
            txt.pack(fill='both', expand=True, padx=10, pady=10)
            nb.add(frame, text=title)

        # Suggestion area under the tabs
        foot = tk.Frame(modal, bg='#f8f8f8')
        foot.pack(fill='x', padx=12, pady=8)

        sug_label = tk.Label(foot, text="Any suggestions for features? (optional)", font=('Segoe UI', 10), bg='#f8f8f8')
        sug_label.pack(anchor='w')

        sug_entry = tk.Text(foot, height=4, wrap='word', font=('Segoe UI', 10))
        sug_entry.pack(fill='x', pady=(6,6))

        bottom = tk.Frame(foot, bg='#f8f8f8')
        bottom.pack(fill='x')

        def _send_suggestion():
            txt = sug_entry.get('1.0', 'end').strip()
            if txt:
                try:
                    fn = os.path.join(os.path.expanduser('~'), '.filebrowser_suggestions.txt')
                    with open(fn, 'a', encoding='utf-8') as fh:
                        fh.write(f"{datetime.now().isoformat()} - {txt}\n\n")
                    messagebox.showinfo('Thanks', 'Thanks — your suggestion was recorded.')
                    sug_entry.delete('1.0', 'end')
                except Exception as e:
                    messagebox.showerror('Error', f'Could not save suggestion: {e}')
            # No startup preference to save (always show use-cases band)

        btn_frame = tk.Frame(bottom, bg='#f8f8f8')
        btn_frame.pack(side='right')

        send_btn = tk.Button(btn_frame, text='Send Suggestion', bg='#0078d4', fg='white', relief='flat', command=_send_suggestion)
        send_btn.pack(side='left', padx=(0,8))

        close_btn = tk.Button(btn_frame, text='Close', command=modal.destroy)
        close_btn.pack(side='left')

        
    
    def open_url(self, url):
        """Open URL in browser"""
        import webbrowser
        webbrowser.open(url)
    
    def toggle_key_visibility(self):
        """Toggle API key visibility"""
        if self.key_entry_widget['show'] == '*':
            self.key_entry_widget['show'] = ''
            self.show_key_btn['text'] = 'Hide Key'
        else:
            self.key_entry_widget['show'] = '*'
            self.show_key_btn['text'] = 'Show Key'
    
    def save_api_key(self, modal):
        """Save API key"""
        key = self.key_entry.get().strip()
        if not key:
            messagebox.showwarning("Warning", "Please enter an API key")
            return
        
        self.api_key = key
        self.save_config()
        messagebox.showinfo("Success", "API key saved successfully!")
        modal.destroy()
    
    def delete_api_key(self, modal):
        """Delete API key"""
        if messagebox.askyesno("Confirm Delete", "Are you sure you want to delete the API key?"):
            self.api_key = ''
            self.save_config()
            messagebox.showinfo("Success", "API key deleted successfully!")
            modal.destroy()

    def validate_api_connection(self, modal=None):
        """Validate API key and show results in a dialog"""
        key = self.key_entry.get().strip() if hasattr(self, 'key_entry') else self.api_key
        if not key:
            messagebox.showwarning('No API Key', 'Please enter your API key first')
            return

        # Create short status modal if not provided
        created_local_modal = False
        if modal is None:
            created_local_modal = True
            modal = tk.Toplevel(self.root)
            modal.title('Validating API')
            modal.geometry('400x200')
            modal.transient(self.root)
            modal.grab_set()
            tk.Label(modal, text='Validating API key, please wait...').pack(pady=20)


        def work():
            try:
                from gemini_ai_helper import GeminiAI
                ai = GeminiAI(key)
                res = ai.validate_api()
                if res.get('ok'):
                    models = res.get('models', [])[:30]
                    msg = f"API OK. Models found: {len(models)}\n\n" + '\n'.join(models[:30])
                    self.root.after(0, lambda: messagebox.showinfo('API Validation', msg))
                else:
                    err = res.get('error') or 'Unknown error during validation'
                    self.root.after(0, lambda: messagebox.showerror('API Validation Failed', str(err)))
            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror('API Validation Failed', str(e)))
            finally:
                try:
                    if created_local_modal:
                        modal.destroy()
                except Exception:
                    pass

        t = threading.Thread(target=work)
        t.daemon = True
        t.start()

    def _render_usecases_band(self, parent):
        """Render the inline use-cases band on the startup page."""
        band = tk.Frame(parent, bg='white', relief='raised', bd=1)
        band.pack(fill='x', padx=40, pady=(10, 6))

        # Create a container that holds 5 cards horizontally
        cards = tk.Frame(band, bg='white')
        cards.pack(fill='x', padx=10, pady=10)

        usecases = [
            ("Smart Folder Summary ⭐", "Analyze text files, produce brief overview, cache summaries."),
            ("Document Q&A 🎯", "Select a file and ask questions about its content."),
            ("Multi-File Search 🔍", "Find mentions across files, compare documents, cross-reference."),
            ("Content Extraction 📋", "Extract tables, action items, dates from documents."),
            ("File Organization 📁", "Suggest names, find duplicates, recommend archives.")
        ]

        for title, blurb in usecases:
            card = tk.Frame(cards, bg='#ffffff', bd=0, relief='flat')
            card.pack(side='left', fill='both', expand=True, padx=6)
            t = tk.Label(card, text=title, font=('Segoe UI', 10, 'bold'), bg='white', fg='#333')
            t.pack(anchor='n', pady=(4,2))
            l = tk.Label(card, text=blurb, font=('Segoe UI', 9), bg='white', fg='#555', wraplength=180, justify='left')
            l.pack(anchor='n')
            more = tk.Button(card, text='More →', bg='white', fg='#0078d4', relief='flat', cursor='hand2', command=self.show_use_cases_modal)
            more.pack(anchor='s', pady=(10,4))

        # bottom controls: show on startup and suggestion
        controls = tk.Frame(band, bg='white')
        controls.pack(fill='x', padx=10, pady=(6,8))



        sug_lbl = tk.Label(controls, text='Suggestions:', bg='white', font=('Segoe UI', 9))
        sug_lbl.pack(side='left', padx=(10,6))
        sug_entry = tk.Entry(controls, font=('Segoe UI', 9), width=50)
        sug_entry.pack(side='left', padx=(0,6))
        def _send():
            txt = sug_entry.get().strip()
            if not txt:
                messagebox.showwarning('Empty', 'Please type a suggestion or tip before sending')
                return
            try:
                fn = os.path.join(os.path.expanduser('~'), '.filebrowser_suggestions.txt')
                with open(fn, 'a', encoding='utf-8') as fh:
                    fh.write(f"{datetime.now().isoformat()} - {txt}\n\n")
                messagebox.showinfo('Thanks', 'Thanks — your suggestion was recorded.')
                sug_entry.delete(0, 'end')
            except Exception as e:
                messagebox.showerror('Error', f'Could not save suggestion: {e}')

        send_btn = tk.Button(controls, text='Send', bg='#0078d4', fg='white', relief='flat', command=_send)
        send_btn.pack(side='left')



    def show_page1(self):
        for widget in self.root.winfo_children():
            widget.destroy()
        
        frame = tk.Frame(self.root, bg='#f0f0f0')
        frame.pack(expand=True)
        
        title = tk.Label(frame, text="File Browser", font=('Segoe UI', 24, 'bold'), bg='#f0f0f0', fg='#333')
        title.pack(pady=20)
        
        instructions = tk.Label(frame, text="Enter folder path:", font=('Segoe UI', 12), bg='#f0f0f0', fg='#666')
        instructions.pack(pady=10)
        
        self.path_entry = tk.Entry(frame, font=('Segoe UI', 11), width=50, relief='solid', borderwidth=1)
        self.path_entry.pack(pady=10, ipady=8)
        self.path_entry.insert(0, r"H:\cod\Docs Dec")
        
        enter_btn = tk.Button(
            frame, 
            text="Enter", 
            font=('Segoe UI', 11, 'bold'),
            bg='#0078d4',
            fg='white',
            relief='flat',
            padx=40,
            pady=10,
            cursor='hand2',
            command=self.validate_and_proceed
        )
        enter_btn.pack(pady=20)
        
        self.path_entry.bind('<Return>', lambda e: self.validate_and_proceed())

        # Best Use Cases band (shown inline on startup)
        self._render_usecases_band(frame)

    
    def validate_and_proceed(self):
        path = self.path_entry.get().strip()
        
        if not path:
            messagebox.showerror("Error", "Please enter a folder path")
            return
        
        if not os.path.exists(path):
            messagebox.showerror("Error", "Path does not exist")
            return
        
        if not os.path.isdir(path):
            messagebox.showerror("Error", "Path is not a folder")
            return
        
        self.folder_path = path
        self.add_to_recent(path)
        self.show_page2()
    
    def show_page2(self):
        for widget in self.root.winfo_children():
            widget.destroy()
        
        main_frame = tk.Frame(self.root, bg='#f0f0f0')
        main_frame.pack(fill='both', expand=True)
        
        # Top bar - Split into two rows
        top_bar = tk.Frame(main_frame, bg='white')
        top_bar.pack(fill='x', side='top')
        
        # First row - Icon, Title, Menu items
        first_row = tk.Frame(top_bar, bg='white', height=40)
        first_row.pack(fill='x')
        first_row.pack_propagate(False)
        
        # Icon + File Browser
        title_frame = tk.Frame(first_row, bg='white')
        title_frame.pack(side='left', padx=15, pady=8)
        
        icon_label = tk.Label(
            title_frame,
            text="📁",
            font=('Segoe UI', 16),
            bg='white'
        )
        icon_label.pack(side='left', padx=(0, 8))
        
        app_name = tk.Label(
            title_frame,
            text="File Browser",
            font=('Segoe UI', 13, 'bold'),
            bg='white',
            fg='#333'
        )
        app_name.pack(side='left')
        
        # Menu items on the right
        menu_frame = tk.Frame(first_row, bg='white')
        menu_frame.pack(side='right', padx=15, pady=8)
        
        settings_btn = tk.Button(
            menu_frame,
            text="Settings",
            font=('Segoe UI', 10),
            bg='white',
            fg='#333',
            relief='flat',
            cursor='hand2',
            padx=15,
            pady=5,
            command=self.show_settings_modal
        )
        settings_btn.pack(side='right', padx=5)
        
        recent_btn = tk.Button(
            menu_frame,
            text="Recent",
            font=('Segoe UI', 10),
            bg='white',
            fg='#333',
            relief='flat',
            cursor='hand2',
            padx=15,
            pady=5
        )
        recent_btn.pack(side='right', padx=5)
        recent_btn.bind('<Button-1>', self.show_recent_menu)
        
        # Separator line
        sep_line = tk.Frame(top_bar, bg='#e0e0e0', height=1)
        sep_line.pack(fill='x')
        
        # Second row - Back button and path
        second_row = tk.Frame(top_bar, bg='white', height=35)
        second_row.pack(fill='x')
        second_row.pack_propagate(False)
        
        # Back button and path
        nav_frame = tk.Frame(second_row, bg='white')
        nav_frame.pack(side='left', fill='x', expand=True, padx=15, pady=5)
        
        back_btn = tk.Button(
            nav_frame,
            text="← Back",
            font=('Segoe UI', 9),
            bg='white',
            fg='#0078d4',
            relief='flat',
            cursor='hand2',
            command=self.show_page1
        )
        back_btn.pack(side='left', padx=(0, 15))
        
        path_label = tk.Label(
            nav_frame,
            text=self.folder_path,
            font=('Segoe UI', 9),
            bg='white',
            fg='#666',
            anchor='w'
        )
        path_label.pack(side='left', fill='x', expand=True)
        
        # Content area
        content_frame = tk.Frame(main_frame, bg='#f0f0f0')
        content_frame.pack(fill='both', expand=True, padx=10, pady=10)
        
        # Create PanedWindow for resizable sections
        main_paned = tk.PanedWindow(content_frame, orient=tk.HORIZONTAL, 
                                     sashwidth=5, sashrelief=tk.RAISED, 
                                     bg='#e0e0e0', bd=0)
        main_paned.pack(fill='both', expand=True)
        
        # Left sidebar - TreeView
        left_frame = tk.Frame(main_paned, bg='white', relief='solid', borderwidth=1, width=300)
        
        left_title_frame = tk.Frame(left_frame, bg='white')
        left_title_frame.pack(fill='x', padx=10, pady=10)
        
        left_title = tk.Label(
            left_title_frame,
            text="Files and Folders",
            font=('Segoe UI', 11, 'bold'),
            bg='white',
            fg='#333',
            anchor='w'
        )
        left_title.pack(side='left')

        # Search widget (MVP)
        search_frame = tk.Frame(left_title_frame, bg='white')
        search_frame.pack(side='right')
        self.search_entry = tk.Entry(search_frame, font=('Segoe UI', 9), width=20, relief='solid', borderwidth=1)
        self.search_entry.pack(side='left', padx=(0,5), ipady=3)
        search_btn = tk.Button(search_frame, text="🔎", font=('Segoe UI', 9), bg='white', relief='flat', cursor='hand2', command=self.open_search_modal)
        search_btn.pack(side='left')
        self.search_entry.bind('<Return>', lambda e: self.open_search_modal())
        
        # Minimize/Maximize button for left panel
        self.left_minimized = False
        self.left_min_btn = tk.Button(
            left_title_frame,
            text="◀",
            font=('Segoe UI', 10),
            bg='white',
            fg='#666',
            relief='flat',
            cursor='hand2',
            padx=5,
            command=self.toggle_left_panel
        )
        self.left_min_btn.pack(side='right')
        
        tree_frame = tk.Frame(left_frame, bg='white')
        tree_frame.pack(fill='both', expand=True, padx=10, pady=(0, 10))
        
        vsb = tk.Scrollbar(tree_frame, orient='vertical')
        vsb.pack(side='right', fill='y')
        
        self.tree = ttk.Treeview(
            tree_frame,
            yscrollcommand=vsb.set,
            selectmode='browse'
        )
        self.tree.pack(fill='both', expand=True)
        
        vsb.config(command=self.tree.yview)
        
        style = ttk.Style()
        style.configure('Treeview', font=('Segoe UI', 9), rowheight=22)
        style.configure('Treeview.Heading', font=('Segoe UI', 9, 'bold'))
        
        self.tree['show'] = 'tree'
        
        self.tree.bind('<<TreeviewSelect>>', self.on_tree_select)
        self.tree.bind('<<TreeviewOpen>>', self.on_tree_open)
        
        self.populate_tree()
        
        # Add left panel to paned window
        main_paned.add(left_frame, minsize=50)
        
        # Right side container
        right_container = tk.Frame(main_paned, bg='#f0f0f0')
        
        # Create vertical PanedWindow for top/bottom sections
        vertical_paned = tk.PanedWindow(right_container, orient=tk.VERTICAL,
                                        sashwidth=5, sashrelief=tk.RAISED,
                                        bg='#e0e0e0', bd=0)
        vertical_paned.pack(fill='both', expand=True)
        
        # Top section - Details with tabs
        top_section = tk.Frame(vertical_paned, bg='white', relief='solid', borderwidth=1)
        
        # Tab buttons frame with minimize button
        tab_frame = tk.Frame(top_section, bg='#f5f5f5', height=35)
        tab_frame.pack(fill='x')
        tab_frame.pack_propagate(False)
        
        self.folder_tab_btn = tk.Button(
            tab_frame,
            text="Folder Details",
            font=('Segoe UI', 9),
            bg='white',
            fg='#333',
            relief='flat',
            cursor='hand2',
            padx=20,
            pady=6,
            command=lambda: self.switch_detail_tab('folder')
        )
        self.folder_tab_btn.pack(side='left', padx=2, pady=4)
        
        self.file_tab_btn = tk.Button(
            tab_frame,
            text="File Details",
            font=('Segoe UI', 9),
            bg='#f5f5f5',
            fg='#666',
            relief='flat',
            cursor='hand2',
            padx=20,
            pady=6,
            command=lambda: self.switch_detail_tab('file')
        )
        self.file_tab_btn.pack(side='left', padx=2, pady=4)
        
        # Minimize button for top section
        self.top_minimized = False
        self.top_min_btn = tk.Button(
            tab_frame,
            text="▲",
            font=('Segoe UI', 10),
            bg='#f5f5f5',
            fg='#666',
            relief='flat',
            cursor='hand2',
            padx=5,
            command=self.toggle_top_panel
        )
        self.top_min_btn.pack(side='right', padx=5)
        
        # Details content area - TWO COLUMN LAYOUT
        self.details_content = tk.Frame(top_section, bg='white')
        self.details_content.pack(fill='both', expand=True, padx=10, pady=10)
        
        # Initially show folder details
        self.current_detail_tab = 'folder'
        self.create_folder_details_view()
        
        # Add top section to vertical paned
        vertical_paned.add(top_section, minsize=35, height=200)
        
        # Bottom section - AI tabs
        bottom_section = tk.Frame(vertical_paned, bg='white', relief='solid', borderwidth=1)
        
        # AI Tab buttons with minimize button
        ai_tab_frame = tk.Frame(bottom_section, bg='#f5f5f5', height=35)
        ai_tab_frame.pack(fill='x')
        ai_tab_frame.pack_propagate(False)
        
        self.ai_summary_tab_btn = tk.Button(
            ai_tab_frame,
            text="AI Summary",
            font=('Segoe UI', 9),
            bg='white',
            fg='#333',
            relief='flat',
            cursor='hand2',
            padx=20,
            pady=6,
            command=lambda: self.switch_ai_tab('summary')
        )
        self.ai_summary_tab_btn.pack(side='left', padx=2, pady=4)
        
        self.ai_chat_tab_btn = tk.Button(
            ai_tab_frame,
            text="Chat",
            font=('Segoe UI', 9),
            bg='#f5f5f5',
            fg='#666',
            relief='flat',
            cursor='hand2',
            padx=20,
            pady=6,
            command=lambda: self.switch_ai_tab('chat')
        )
        self.ai_chat_tab_btn.pack(side='left', padx=2, pady=4)
        
        # Minimize button for bottom section
        self.bottom_minimized = False
        self.bottom_min_btn = tk.Button(
            ai_tab_frame,
            text="▼",
            font=('Segoe UI', 10),
            bg='#f5f5f5',
            fg='#666',
            relief='flat',
            cursor='hand2',
            padx=5,
            command=self.toggle_bottom_panel
        )
        self.bottom_min_btn.pack(side='right', padx=5)
        
        # AI content area
        self.ai_content = tk.Frame(bottom_section, bg='white')
        self.ai_content.pack(fill='both', expand=True, padx=10, pady=10)
        
        # Initially show AI summary
        self.current_ai_tab = 'summary'
        self.create_ai_summary_view()
        
        # Add bottom section to vertical paned
        vertical_paned.add(bottom_section, minsize=35, height=200)
        
        # Add right container to main paned
        main_paned.add(right_container, minsize=200)
        
        # Store references for resizing
        self.main_paned = main_paned
        self.vertical_paned = vertical_paned
        self.left_frame = left_frame
        self.top_section = top_section
        self.bottom_section = bottom_section
    
    def toggle_left_panel(self):
        """Toggle left panel minimize/maximize"""
        if self.left_minimized:
            # Restore
            self.main_paned.paneconfigure(self.left_frame, minsize=50, width=300)
            self.left_min_btn.config(text="◀")
            self.left_minimized = False
        else:
            # Minimize
            self.main_paned.paneconfigure(self.left_frame, minsize=50, width=50)
            self.left_min_btn.config(text="▶")
            self.left_minimized = True
    
    def toggle_top_panel(self):
        """Toggle top panel minimize/maximize"""
        if self.top_minimized:
            # Restore
            self.vertical_paned.paneconfigure(self.top_section, minsize=35, height=200)
            self.top_min_btn.config(text="▲")
            self.details_content.pack(fill='both', expand=True, padx=10, pady=10)
            self.top_minimized = False
        else:
            # Minimize
            self.vertical_paned.paneconfigure(self.top_section, minsize=35, height=35)
            self.top_min_btn.config(text="▼")
            self.details_content.pack_forget()
            self.top_minimized = True
    
    def toggle_bottom_panel(self):
        """Toggle bottom panel minimize/maximize"""
        if self.bottom_minimized:
            # Restore
            self.vertical_paned.paneconfigure(self.bottom_section, minsize=35, height=200)
            self.bottom_min_btn.config(text="▼")
            self.ai_content.pack(fill='both', expand=True, padx=10, pady=10)
            self.bottom_minimized = False
        else:
            # Minimize
            self.vertical_paned.paneconfigure(self.bottom_section, minsize=35, height=35)
            self.bottom_min_btn.config(text="▲")
            self.ai_content.pack_forget()
            self.bottom_minimized = True
    
    def switch_detail_tab(self, tab):
        """Switch between folder and file details tabs"""
        self.current_detail_tab = tab
        
        # Update button styles
        if tab == 'folder':
            self.folder_tab_btn.config(bg='white', fg='#333')
            self.file_tab_btn.config(bg='#f5f5f5', fg='#666')
            self.create_folder_details_view()
        else:
            self.folder_tab_btn.config(bg='#f5f5f5', fg='#666')
            self.file_tab_btn.config(bg='white', fg='#333')
            self.create_file_details_view()
    
    def switch_ai_tab(self, tab):
        """Switch between AI summary and chat tabs"""
        self.current_ai_tab = tab
        
        # Update button styles
        if tab == 'summary':
            self.ai_summary_tab_btn.config(bg='white', fg='#333')
            self.ai_chat_tab_btn.config(bg='#f5f5f5', fg='#666')
            self.create_ai_summary_view()
        else:
            self.ai_summary_tab_btn.config(bg='#f5f5f5', fg='#666')
            self.ai_chat_tab_btn.config(bg='white', fg='#333')
            self.create_ai_chat_view()
    
    def create_folder_details_view(self):
        """Create folder details view with two columns"""
        for widget in self.details_content.winfo_children():
            widget.destroy()
        
        # Left column - Basic info
        left_col = tk.Frame(self.details_content, bg='white')
        left_col.pack(side='left', fill='both', expand=True, padx=(0, 5))
        
        left_label = tk.Label(left_col, text="Basic Info", font=('Segoe UI', 9, 'bold'), 
                             bg='white', fg='#666', anchor='w')
        left_label.pack(fill='x', pady=(0, 5))
        
        self.folder_basic_text = tk.Text(
            left_col,
            font=('Segoe UI', 9),
            bg='#f9f9f9',
            fg='#333',
            relief='solid',
            borderwidth=1,
            wrap='word',
            height=5,
            state='disabled'
        )
        self.folder_basic_text.pack(fill='both', expand=True)

        # Buttons for folder summary and organization suggestions
        fbtn_frame = tk.Frame(left_col, bg='white')
        fbtn_frame.pack(fill='x', pady=(6, 0))
        gen_btn = tk.Button(fbtn_frame, text="📝 Generate Summary", font=('Segoe UI', 9, 'bold'), bg='#0078d4', fg='white', relief='flat', cursor='hand2', command=self.generate_folder_smart_summary)
        gen_btn.pack(side='left')
        suggest_btn = tk.Button(fbtn_frame, text="🔧 Suggestions", font=('Segoe UI', 9), bg='#e0e0e0', fg='#333', relief='flat', cursor='hand2', command=self.open_org_suggestions_modal)
        suggest_btn.pack(side='left', padx=(8,0))
        
        # Right column - Metadata
        right_col = tk.Frame(self.details_content, bg='white')
        right_col.pack(side='right', fill='both', expand=True, padx=(5, 0))
        
        right_label = tk.Label(right_col, text="Metadata", font=('Segoe UI', 9, 'bold'), 
                              bg='white', fg='#666', anchor='w')
        right_label.pack(fill='x', pady=(0, 5))
        
        self.folder_metadata_text = tk.Text(
            right_col,
            font=('Segoe UI', 9),
            bg='#f9f9f9',
            fg='#333',
            relief='solid',
            borderwidth=1,
            wrap='word',
            height=5,
            state='disabled'
        )
        self.folder_metadata_text.pack(fill='both', expand=True)
        
        self.update_text_widget(self.folder_basic_text, "Select a folder")
        self.update_text_widget(self.folder_metadata_text, "No metadata available")
    
    def create_file_details_view(self):
        """Create file details view with two columns"""
        for widget in self.details_content.winfo_children():
            widget.destroy()
        
        # Left column - Basic info
        left_col = tk.Frame(self.details_content, bg='white')
        left_col.pack(side='left', fill='both', expand=True, padx=(0, 5))
        
        left_label = tk.Label(left_col, text="File Info", font=('Segoe UI', 9, 'bold'), 
                             bg='white', fg='#666', anchor='w')
        left_label.pack(fill='x', pady=(0, 5))
        
        self.file_basic_text = tk.Text(
            left_col,
            font=('Segoe UI', 9),
            bg='#f9f9f9',
            fg='#333',
            relief='solid',
            borderwidth=1,
            wrap='word',
            height=5,
            state='disabled'
        )
        self.file_basic_text.pack(fill='both', expand=True)

        # Button to view file content (uses cached extractor)
        btn_frame = tk.Frame(left_col, bg='white')
        btn_frame.pack(fill='x', pady=(6, 0))
        view_btn = tk.Button(btn_frame, text="View File Details", font=('Segoe UI', 9, 'bold'), bg='#e0e0e0', fg='#333', relief='flat', cursor='hand2', command=self.show_file_content_modal)
        view_btn.pack(side='left')
        ask_btn = tk.Button(btn_frame, text="💬 Ask About This File", font=('Segoe UI', 9), bg='#107c10', fg='white', relief='flat', cursor='hand2', command=self.start_file_chat)
        ask_btn.pack(side='left', padx=(8,0))
        
        # Right column - Metadata
        right_col = tk.Frame(self.details_content, bg='white')
        right_col.pack(side='right', fill='both', expand=True, padx=(5, 0))
        
        right_label = tk.Label(right_col, text="Metadata", font=('Segoe UI', 9, 'bold'), 
                              bg='white', fg='#666', anchor='w')
        right_label.pack(fill='x', pady=(0, 5))
        
        self.file_metadata_text = tk.Text(
            right_col,
            font=('Segoe UI', 9),
            bg='#f9f9f9',
            fg='#333',
            relief='solid',
            borderwidth=1,
            wrap='word',
            height=5,
            state='disabled'
        )
        self.file_metadata_text.pack(fill='both', expand=True)
        
        self.update_text_widget(self.file_basic_text, "Select a file")
        self.update_text_widget(self.file_metadata_text, "No metadata available")
    
    def create_ai_summary_view(self):
        """Create AI summary view"""
        for widget in self.ai_content.winfo_children():
            widget.destroy()
        
        # Button frame with Generate and Export buttons
        btn_frame = tk.Frame(self.ai_content, bg='white')
        btn_frame.pack(fill='x', pady=(0, 10))
        
        generate_btn = tk.Button(
            btn_frame,
            text="🤖 Generate AI Summary",
            font=('Segoe UI', 10, 'bold'),
            bg='#0078d4',
            fg='white',
            relief='flat',
            cursor='hand2',
            padx=20,
            pady=8,
            command=self.generate_ai_summary
        )
        generate_btn.pack(side='left', padx=(0, 5))
        
        export_btn = tk.Button(
            btn_frame,
            text="💾 Export Summary",
            font=('Segoe UI', 10),
            bg='#107c10',
            fg='white',
            relief='flat',
            cursor='hand2',
            padx=20,
            pady=8,
            command=self.export_summary
        )
        export_btn.pack(side='left')
        
        # Summary text area
        scroll = tk.Scrollbar(self.ai_content)
        scroll.pack(side='right', fill='y')
        
        self.ai_summary_text = tk.Text(
            self.ai_content,
            font=('Segoe UI', 9),
            bg='#f9f9f9',
            fg='#333',
            relief='flat',
            wrap='word',
            yscrollcommand=scroll.set,
            state='disabled'
        )
        self.ai_summary_text.pack(fill='both', expand=True)
        scroll.config(command=self.ai_summary_text.yview)
        
        self.update_text_widget(self.ai_summary_text, "Click 'Generate AI Summary' to analyze the selected folder or file")
    
    def export_summary(self):
        """Export summary to a file"""
        summary_text = self.ai_summary_text.get('1.0', 'end').strip()
        
        if not summary_text or summary_text == "Click 'Generate AI Summary' to analyze the selected folder or file":
            messagebox.showwarning("No Summary", "Please generate a summary first before exporting.")
            return
        
        # Get current selected file/folder name for default filename
        selected = self.tree.selection()
        default_name = "summary"
        if selected:
            item_id = selected[0]
            values = self.tree.item(item_id)['values']
            if values:
                file_path = values[0]
                default_name = os.path.splitext(os.path.basename(file_path))[0] + "_summary"
        
        # Ask user for file location
        file_path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt"), ("Markdown files", "*.md"), ("All files", "*.*")],
            initialfile=default_name,
            title="Export Summary"
        )
        
        if file_path:
            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    # Add header with metadata
                    f.write("=" * 60 + "\n")
                    f.write("AI SUMMARY EXPORT\n")
                    f.write("=" * 60 + "\n")
                    f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                    if self.current_selected_path:
                        f.write(f"Source: {self.current_selected_path}\n")
                    f.write("=" * 60 + "\n\n")
                    f.write(summary_text)
                
                messagebox.showinfo("Success", f"Summary exported successfully to:\n{file_path}")
            except Exception as e:
                messagebox.showerror("Export Error", f"Failed to export summary:\n{str(e)}")

    # ---------------- Smart Folder Summary & Organization Suggestions ----------------
    def generate_folder_smart_summary(self):
        """Generate a cached, smart summary for the currently selected folder and show it in the AI Summary tab."""
        if not self.current_selected_path or not os.path.isdir(self.current_selected_path):
            messagebox.showwarning('No Folder', 'Please select a folder first')
            return
        if not self.api_key:
            messagebox.showwarning('API Key Required', 'Please set your Gemini API key in Settings to generate smart folder summaries.')
            return

        folder_path = self.current_selected_path
        self.update_text_widget(self.ai_summary_text, '🔄 Generating Smart Folder Summary...')
        self.switch_ai_tab('summary')

        def work():
            try:
                from gemini_ai_helper import GeminiAI
                ai = GeminiAI(self.api_key)
                summary = ai.generate_summary(folder_path, 'folder')
                # Save to config cache
                self.save_summary_to_cache(folder_path, summary)
                self.root.after(0, lambda: self.update_text_widget(self.ai_summary_text, summary))
            except Exception as e:
                # include full traceback for diagnostics
                tb = traceback.format_exc()
                err = f"Error generating folder summary: {str(e)}\n\nTraceback:\n{tb}"
                # Show and ensure we don't cache error texts
                self.root.after(0, lambda: self.update_text_widget(self.ai_summary_text, err))

        t = threading.Thread(target=work)
        t.daemon = True
        t.start()

    def open_org_suggestions_modal(self):
        """Analyze the current folder and show organization suggestions: duplicates, archive candidates, suggested folder names."""
        if not self.current_selected_path or not os.path.isdir(self.current_selected_path):
            messagebox.showwarning('No Folder', 'Please select a folder first')
            return

        folder_path = self.current_selected_path

        modal = tk.Toplevel(self.root)
        modal.title('Organization Suggestions')
        modal.geometry('800x600')
        modal.transient(self.root)
        modal.grab_set()

        top = tk.Frame(modal)
        top.pack(fill='x', padx=8, pady=8)
        close_btn = tk.Button(top, text='Close', command=modal.destroy)
        close_btn.pack(side='right')

        body = tk.Frame(modal)
        body.pack(fill='both', expand=True, padx=8, pady=8)

        status_lbl = tk.Label(body, text='Analyzing folder...')
        status_lbl.pack(anchor='w')

        content_frame = tk.Frame(body)
        content_frame.pack(fill='both', expand=True, pady=(8,0))

        # Start analysis in background
        def analyze():
            try:
                dup_groups = self._find_duplicates(folder_path)
                archives = self._get_archive_candidates(folder_path)

                # Suggest folder names using AI if available
                suggested_names = []
                if getattr(self, 'api_key', None):
                    try:
                        from gemini_ai_helper import GeminiAI
                        ai = GeminiAI(self.api_key)
                        folder_info = ai._get_folder_info(folder_path)
                        prompt = f"""Given the following folder info:\n{folder_info}\n\nSuggest 3 concise folder names (short phrases) suitable for this folder."""
                        suggested = ai._model_generate(prompt)
                        suggested_names = suggested.strip().split('\n') if suggested else []
                    except Exception:
                        suggested_names = []

                # Render results
                self.root.after(0, lambda: status_lbl.config(text='Analysis complete'))

                # Duplicates
                if dup_groups:
                    lbl = tk.Label(content_frame, text='Exact duplicate files found:', font=('Segoe UI', 9, 'bold'))
                    lbl.pack(anchor='w')
                    for group in dup_groups:
                        gframe = tk.Frame(content_frame)
                        gframe.pack(fill='x', pady=4)
                        tk.Label(gframe, text=', '.join([os.path.relpath(p, folder_path) for p in group]), wraplength=760, justify='left').pack(anchor='w')

                else:
                    tk.Label(content_frame, text='No exact duplicates found.', fg='#666').pack(anchor='w')

                # Archive candidates
                tk.Label(content_frame, text='Archive candidates (old files):', font=('Segoe UI', 9, 'bold')).pack(anchor='w', pady=(8,0))
                if archives:
                    for a in archives:
                        tk.Label(content_frame, text=f"{os.path.relpath(a, folder_path)}", fg='#333').pack(anchor='w')
                else:
                    tk.Label(content_frame, text='No archive candidates found (or folder is recent).', fg='#666').pack(anchor='w')

                # Suggested names
                tk.Label(content_frame, text='Suggested folder names (AI):', font=('Segoe UI', 9, 'bold')).pack(anchor='w', pady=(8,0))
                if suggested_names:
                    for s in suggested_names:
                        tk.Label(content_frame, text=s.strip(), fg='#333').pack(anchor='w')
                else:
                    tk.Label(content_frame, text='No suggestions (AI unavailable or no suggestions).', fg='#666').pack(anchor='w')

            except Exception as e:
                self.root.after(0, lambda: status_lbl.config(text=f'Error during analysis: {str(e)}'))

        t = threading.Thread(target=analyze)
        t.daemon = True
        t.start()

    def _find_duplicates(self, folder_path, limit=1000):
        """Find exact duplicate files by md5 hash. Returns list of groups (each a list of paths)."""
        hashes = {}
        groups = []
        checked = 0
        for root, dirs, files in os.walk(folder_path):
            for fname in files:
                if checked >= limit:
                    break
                path = os.path.join(root, fname)
                try:
                    h = hashlib.md5()
                    with open(path, 'rb') as f:
                        while True:
                            chunk = f.read(8192)
                            if not chunk:
                                break
                            h.update(chunk)
                    digest = h.hexdigest()
                    hashes.setdefault(digest, []).append(path)
                except Exception:
                    pass
                checked += 1
            if checked >= limit:
                break

        for k, v in hashes.items():
            if len(v) > 1:
                groups.append(v)
        return groups

    def _get_archive_candidates(self, folder_path, days=365, limit=1000):
        """Return list of files older than `days` days (based on mtime)."""
        candidates = []
        cutoff = datetime.now().timestamp() - days * 24 * 60 * 60
        checked = 0
        for root, dirs, files in os.walk(folder_path):
            for fname in files:
                if checked >= limit:
                    break
                path = os.path.join(root, fname)
                try:
                    m = os.path.getmtime(path)
                    if m < cutoff:
                        candidates.append(path)
                except Exception:
                    pass
                checked += 1
            if checked >= limit:
                break
        return candidates

    def start_file_chat(self):
        """Start a chat session scoped to the currently selected file and switch to Chat tab."""
        if not self.current_selected_path or not os.path.isfile(self.current_selected_path):
            messagebox.showwarning('No File', 'Please select a file first')
            return
        if not self.api_key:
            messagebox.showwarning('API Key Required', 'Please set your Gemini API key in Settings to use Chat')
            return

        path = self.current_selected_path
        self.switch_ai_tab('chat')
        self.update_text_widget(self.chat_text, "🤖 Starting chat session...")

        def work():
            try:
                from gemini_ai_helper import GeminiAI
                self.gemini_ai = GeminiAI(self.api_key)

                if not self.gemini_ai.is_ready():
                    msg = ("AI model initialization failed. Please ensure you have a recent GenAI client installed:\n\n"
                           "  pip install --upgrade google-genai\n\n"
                           "Then restart the app and ensure your API key is set in Settings.")
                    self.root.after(0, lambda: self.update_text_widget(self.chat_text, f"❌ Error: {msg}"))
                    return

                msg = self.gemini_ai.start_chat(path, 'file')
                self.root.after(0, lambda: self.update_text_widget(self.chat_text, msg))
            except Exception as e:
                # Provide targeted guidance for the common model API not found error
                if 'model API not found' in str(e):
                    msg = ("Could not access model API. Please install or upgrade the official GenAI client:\n\n"
                           "  pip install --upgrade google-genai\n\n"
                           "And verify your API key in Settings.")
                    self.root.after(0, lambda: self.update_text_widget(self.chat_text, f"❌ Error: {msg}"))
                else:
                    self.root.after(0, lambda: self.update_text_widget(self.chat_text, f"Error starting chat: {str(e)}"))

        t = threading.Thread(target=work)
        t.daemon = True
        t.start()
    # ---------------- end Smart Folder & Suggestions ----------------

    
    def create_ai_chat_view(self):
        """Create AI chat view"""
        for widget in self.ai_content.winfo_children():
            widget.destroy()
        
        # Chat display area
        scroll = tk.Scrollbar(self.ai_content)
        scroll.pack(side='right', fill='y')
        
        self.chat_text = tk.Text(
            self.ai_content,
            font=('Segoe UI', 9),
            bg='#f9f9f9',
            fg='#333',
            relief='flat',
            wrap='word',
            height=8,
            yscrollcommand=scroll.set,
            state='disabled'
        )
        self.chat_text.pack(fill='both', expand=True, pady=(0, 10))
        scroll.config(command=self.chat_text.yview)
        
        # Input area
        input_frame = tk.Frame(self.ai_content, bg='white')
        input_frame.pack(fill='x', side='bottom')
        
        self.chat_input = tk.Entry(
            input_frame,
            font=('Segoe UI', 10),
            relief='solid',
            borderwidth=1
        )
        self.chat_input.pack(side='left', fill='x', expand=True, ipady=6, padx=(0, 5))
        
        send_btn = tk.Button(
            input_frame,
            text="Send",
            font=('Segoe UI', 10, 'bold'),
            bg='#0078d4',
            fg='white',
            relief='flat',
            cursor='hand2',
            padx=20,
            pady=6,
            command=self.send_chat_message
        )
        send_btn.pack(side='right')
        
        self.chat_input.bind('<Return>', lambda e: self.send_chat_message())
        
        self.update_text_widget(self.chat_text, "Chat with AI about the selected file or folder...\n\nType your question below.")
    
    
    def update_text_widget(self, widget, text):
        """Update text widget content"""
        widget.config(state='normal')
        widget.delete('1.0', 'end')
        widget.insert('1.0', text)
        widget.config(state='disabled')
    
    def populate_tree(self):
        try:
            for item in self.tree.get_children():
                self.tree.delete(item)
            
            root_name = os.path.basename(self.folder_path)
            root_id = self.tree.insert('', 'end', text=f"📁 {root_name}", open=True, 
                                       values=(self.folder_path,))
            
            self.add_tree_items(self.folder_path, root_id)
            
        except Exception as e:
            messagebox.showerror("Error", f"Error reading folder: {str(e)}")
    
    def add_tree_items(self, path, parent_id):
        try:
            items = os.listdir(path)
            
            folders = sorted([item for item in items if os.path.isdir(os.path.join(path, item))])
            files = sorted([item for item in items if os.path.isfile(os.path.join(path, item))])
            
            for folder in folders:
                folder_path = os.path.join(path, folder)
                folder_id = self.tree.insert(parent_id, 'end', text=f"📁 {folder}", 
                                            values=(folder_path, 'folder'))
                
                try:
                    if os.listdir(folder_path):
                        self.tree.insert(folder_id, 'end', text='Loading...')
                except:
                    pass
            
            for file in files:
                file_path = os.path.join(path, file)
                file_ext = os.path.splitext(file)[1].lower()
                
                if file_ext in ['.md', '.txt']:
                    icon = '📝'
                elif file_ext in ['.docx', '.doc']:
                    icon = '📘'
                elif file_ext in ['.xlsx', '.xls', '.csv']:
                    icon = '📊'
                elif file_ext in ['.pdf']:
                    icon = '📕'
                elif file_ext in ['.jpg', '.jpeg', '.png', '.gif']:
                    icon = '🖼️'
                else:
                    icon = '📄'
                
                self.tree.insert(parent_id, 'end', text=f"{icon} {file}", 
                               values=(file_path, 'file'))
                
        except Exception as e:
            print(f"Error adding items: {e}")
    
    def on_tree_open(self, event):
        item_id = self.tree.focus()
        if not item_id:
            return
        
        children = self.tree.get_children(item_id)
        if children and self.tree.item(children[0])['text'] == 'Loading...':
            self.tree.delete(children[0])
            
            values = self.tree.item(item_id)['values']
            if values:
                folder_path = values[0]
                self.add_tree_items(folder_path, item_id)
    
    def on_tree_select(self, event):
        selected = self.tree.selection()
        if not selected:
            return
        
        item_id = selected[0]
        values = self.tree.item(item_id)['values']
        
        if not values:
            return
        
        file_path = values[0]
        
        # RESET CHAT CONTEXT WHEN SWITCHING FILES
        if self.current_selected_path != file_path:
            self.gemini_ai = None
            self.current_selected_path = file_path
            # Clear chat display if on chat tab
            if hasattr(self, 'chat_text') and self.current_ai_tab == 'chat':
                self.update_text_widget(self.chat_text, "Chat with AI about the selected file or folder...\n\nType your question below.")

            # Pre-cache file content in background for faster QA/search
            def _precache():
                try:
                    if os.path.isfile(file_path):
                        self.get_file_content_cached(file_path)
                except Exception:
                    pass
            tpc = threading.Thread(target=_precache)
            tpc.daemon = True
            tpc.start()
        
        try:
            if os.path.isfile(file_path):
                # Auto-switch to File Details tab
                self.switch_detail_tab('file')
                
                stat_info = os.stat(file_path)
                size = stat_info.st_size
                
                if size < 1024:
                    size_str = f"{size} bytes"
                elif size < 1024 * 1024:
                    size_str = f"{size / 1024:.2f} KB"
                elif size < 1024 * 1024 * 1024:
                    size_str = f"{size / (1024 * 1024):.2f} MB"
                else:
                    size_str = f"{size / (1024 * 1024 * 1024):.2f} GB"
                
                ext = os.path.splitext(file_path)[1]
                filename = os.path.basename(file_path)
                
                # Basic info
                basic = f"Name: {filename}\n\n"
                basic += f"Type: {ext if ext else 'File'}\n\n"
                basic += f"Size: {size_str}\n\n"
                basic += f"Location:\n{os.path.dirname(file_path)}"
                
                # Metadata
                import time
                created = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(stat_info.st_ctime))
                modified = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(stat_info.st_mtime))
                accessed = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(stat_info.st_atime))
                
                metadata = f"Created:\n{created}\n\n"
                metadata += f"Modified:\n{modified}\n\n"
                metadata += f"Accessed:\n{accessed}\n\n"
                metadata += f"Read Only: {'Yes' if not os.access(file_path, os.W_OK) else 'No'}"
                
                if hasattr(self, 'file_basic_text'):
                    self.update_text_widget(self.file_basic_text, basic)
                if hasattr(self, 'file_metadata_text'):
                    self.update_text_widget(self.file_metadata_text, metadata)
            else:
                # Auto-switch to Folder Details tab
                self.switch_detail_tab('folder')
                
                children = self.tree.get_children(item_id)
                if children and self.tree.item(children[0])['text'] == 'Loading...':
                    self.tree.delete(children[0])
                    self.add_tree_items(file_path, item_id)
                    children = self.tree.get_children(item_id)
                
                num_folders = sum(1 for child in children if 'folder' in str(self.tree.item(child)['values']))
                num_files = len(children) - num_folders
                
                foldername = os.path.basename(file_path)
                
                # Basic info
                basic = f"Name: {foldername}\n\n"
                basic += f"Type: Folder\n\n"
                basic += f"Contents:\n{num_folders} folder(s)\n{num_files} file(s)\n\n"
                basic += f"Location:\n{os.path.dirname(file_path)}"
                
                # Metadata
                import time
                stat_info = os.stat(file_path)
                created = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(stat_info.st_ctime))
                modified = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(stat_info.st_mtime))
                
                metadata = f"Created:\n{created}\n\n"
                metadata += f"Modified:\n{modified}\n\n"
                metadata += f"Total Items: {num_folders + num_files}\n\n"
                
                # Calculate total size
                total_size = 0
                try:
                    for root, dirs, files in os.walk(file_path):
                        for f in files:
                            fp = os.path.join(root, f)
                            if os.path.exists(fp):
                                total_size += os.path.getsize(fp)
                    
                    if total_size < 1024:
                        size_str = f"{total_size} bytes"
                    elif total_size < 1024 * 1024:
                        size_str = f"{total_size / 1024:.2f} KB"
                    elif total_size < 1024 * 1024 * 1024:
                        size_str = f"{total_size / (1024 * 1024):.2f} MB"
                    else:
                        size_str = f"{total_size / (1024 * 1024 * 1024):.2f} GB"
                    
                    metadata += f"Total Size: {size_str}"
                except:
                    metadata += f"Total Size: Calculating..."
                
                if hasattr(self, 'folder_basic_text'):
                    self.update_text_widget(self.folder_basic_text, basic)
                if hasattr(self, 'folder_metadata_text'):
                    self.update_text_widget(self.folder_metadata_text, metadata)
                
        except Exception as e:
            error_msg = f"Error reading details:\n{str(e)}"
            if hasattr(self, 'file_basic_text') and self.current_detail_tab == 'file':
                self.update_text_widget(self.file_basic_text, error_msg)
            elif hasattr(self, 'folder_basic_text') and self.current_detail_tab == 'folder':
                self.update_text_widget(self.folder_basic_text, error_msg)
    
    def update_details(self, text):
        """Legacy method for compatibility"""
        pass

    def generate_ai_summary(self):
        """Generate AI summary of selected file/folder with caching"""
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
        
        # Check cache first
        cached_summary = self.get_cached_summary(file_path)
        if cached_summary:
            # If cached content looks like an error, ignore and attempt regenerate; otherwise show cached
            low = cached_summary.strip().lower()
            if low.startswith('error') or 'could not generate' in low or 'error generating' in low or low.startswith('❌'):
                # show cached error but continue and attempt to regenerate to get the real diagnostic
                self.update_text_widget(self.ai_summary_text, "📋 [Cached Summary]\n\n" + cached_summary + "\n\n--- Cached summary appears to contain an error. Attempting to regenerate for full diagnostics... ---")
            else:
                self.update_text_widget(self.ai_summary_text, 
                                       "📋 [Cached Summary]\n\n" + cached_summary + 
                                       "\n\n--- This summary was loaded from cache. Click 'Generate' again to refresh. ---")
                return
        
        self.update_text_widget(self.ai_summary_text, "🔄 Generating AI summary...\n\nAnalyzing content, please wait...")
        self.root.update()
        
        def generate():
            try:
                from gemini_ai_helper import GeminiAI
                ai = GeminiAI(self.api_key)

                # Check model readiness early and show actionable error if not
                if not ai.is_ready():
                    msg = ("AI model initialization failed. This usually means your installed GenAI client\n"
                           "does not expose a compatible model API. Please ensure you have a recent client installed:\n\n"
                           "  pip install --upgrade google-genai\n\n"
                           "Then restart the app. If the problem persists, check your Python environment or use the 'Settings'\n"
                           "menu to verify your API key is set.")
                    self.root.after(0, lambda: self.update_text_widget(self.ai_summary_text, f"❌ Error: {msg}"))
                    return

                file_type = 'file' if os.path.isfile(file_path) else 'folder'
                summary = ai.generate_summary(file_path, file_type)

                # Save to cache
                self.save_summary_to_cache(file_path, summary)

                self.root.after(0, lambda: self.update_text_widget(self.ai_summary_text, summary))
            except Exception as e:
                # Show full diagnostic including traceback to help debug the issue
                tb = traceback.format_exc()
                detailed = f"❌ Error: {str(e)}\n\nTraceback:\n{tb}\n\nPlease check:\n• API key is valid\n• Internet connection is working\n• File is accessible"
                self.root.after(0, lambda: self.update_text_widget(self.ai_summary_text, detailed))

        thread = threading.Thread(target=generate)
        thread.daemon = True
        thread.start()

    # ---------------- Multi-file Search & Compare (MVP) ----------------
    def get_file_content_cached(self, file_path, max_chars=100000):
        """Return file content using a cache; use Gemini extractor if available (requires API key), otherwise use lightweight readers."""
        current_hash = self.get_file_hash(file_path)
        cached = self.content_cache.get(file_path)
        if cached and cached.get('hash') == current_hash:
            return cached.get('content')

        content = ''
        try:
            ext = os.path.splitext(file_path)[1].lower()

            # Prefer Gemini's extractor when API key is available
            if getattr(self, 'api_key', None):
                try:
                    from gemini_ai_helper import GeminiAI
                    ai = GeminiAI(self.api_key)
                    content = ai.extract_file_content(file_path, max_chars=max_chars)
                except Exception:
                    content = ''
            else:
                # Lightweight extraction
                if ext in ['.txt', '.md', '.py', '.js', '.json', '.xml', '.html', '.css', '.csv']:
                    try:
                        with open(file_path, 'r', encoding='utf-8') as f:
                            content = f.read(max_chars)
                    except UnicodeDecodeError:
                        with open(file_path, 'r', encoding='latin-1') as f:
                            content = f.read(max_chars)
                elif ext == '.pdf':
                    try:
                        import PyPDF2
                        pages = []
                        with open(file_path, 'rb') as f:
                            pdf_reader = PyPDF2.PdfReader(f)
                            for page in pdf_reader.pages[:50]:
                                pages.append(page.extract_text() or '')
                        content = '\n'.join(pages)[:max_chars]
                    except Exception:
                        content = ''
                elif ext in ['.docx', '.doc']:
                    try:
                        from docx import Document
                        doc = Document(file_path)
                        paras = [p.text for p in doc.paragraphs]
                        content = '\n'.join(paras)[:max_chars]
                    except Exception:
                        content = ''
                elif ext in ['.xlsx', '.xls']:
                    try:
                        import openpyxl
                        wb = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
                        rows = []
                        for sheet_name in wb.sheetnames[:3]:
                            sheet = wb[sheet_name]
                            for row in sheet.iter_rows(max_row=50, values_only=True):
                                rows.append(' | '.join([str(c) if c is not None else '' for c in row]))
                        content = '\n'.join(rows)[:max_chars]
                    except Exception:
                        content = ''
                else:
                    content = ''
        except Exception as e:
            content = f"Error reading file: {str(e)}"

        self.content_cache[file_path] = {'content': content, 'hash': current_hash}
        return content

    def collect_files_under_folder(self):
        """Return list of all files under the current folder (non-recursive depth-limited could be added later)"""
        files = []
        try:
            for root, dirs, filenames in os.walk(self.folder_path):
                for fn in filenames:
                    files.append(os.path.join(root, fn))
        except Exception:
            pass
        return files

    def snippet_around(self, content, pos, radius=80):
        if not content:
            return ''
        start = max(0, pos - radius)
        end = min(len(content), pos + radius)
        return content[start:end].replace('\n', ' ')

    def open_search_modal(self):
        """Open a modal to run a search and display results"""
        # Get query from entry or ask user
        query = ''
        if hasattr(self, 'search_entry'):
            query = self.search_entry.get().strip()
        if not query:
            query = simpledialog.askstring("Search", "Enter search query:")
            if not query:
                return

        # Create modal
        modal = tk.Toplevel(self.root)
        modal.title(f"Search: {query}")
        modal.geometry("700x500")
        modal.transient(self.root)
        modal.grab_set()

        header = tk.Frame(modal)
        header.pack(fill='x', padx=10, pady=(10, 0))
        info = tk.Label(header, text=f"Searching for: '{query}'", font=('Segoe UI', 10, 'bold'))
        info.pack(side='left')
        # Semantic search checkbox
        semantic_var = tk.BooleanVar(value=False)
        semantic_chk = tk.Checkbutton(header, text='Semantic (AI) search', variable=semantic_var, bg='#f5f5f5')
        semantic_chk.pack(side='right', padx=(0, 8))
        cancel_btn = tk.Button(header, text="Cancel", command=modal.destroy)
        cancel_btn.pack(side='right')

        body = tk.Frame(modal)
        body.pack(fill='both', expand=True, padx=10, pady=10)

        # Progress / results container
        progress_label = tk.Label(body, text='Scanning files...')
        progress_label.pack(anchor='w')

        results_frame = tk.Frame(body, bg='white', relief='solid', borderwidth=1)
        results_frame.pack(fill='both', expand=True, pady=(8, 0))

        canvas = tk.Canvas(results_frame, bg='white')
        canvas.pack(side='left', fill='both', expand=True)
        vsb = tk.Scrollbar(results_frame, orient='vertical', command=canvas.yview)
        vsb.pack(side='right', fill='y')
        canvas.configure(yscrollcommand=vsb.set)

        inner = tk.Frame(canvas, bg='white')
        canvas.create_window((0, 0), window=inner, anchor='nw')

        def on_config(event):
            canvas.configure(scrollregion=canvas.bbox('all'))
        inner.bind('<Configure>', on_config)

        # Start search in background
        def run_search():
            results = self.perform_text_search(query, progress_label, semantic=semantic_var.get())
            # Populate results
            self.root.after(0, lambda: self.show_search_results_modal(modal, inner, results, progress_label))

        t = threading.Thread(target=run_search)
        t.daemon = True
        t.start()

    def perform_text_search(self, query, progress_label=None, semantic=False):
        """Scan files under current folder and return matches [{'path','snippet','pos'}].

        If semantic=True and an API key is available, the method will use the model
        to check files for relevance (limited to a reasonable number to avoid cost).
        """
        matches = []
        files = self.collect_files_under_folder()
        total = len(files)
        limit = 1000  # hard limit to avoid huge scans (could be configurable)
        checked = 0

        q = query.lower()

        # Safe UI updater for progress label (guard against the label being destroyed)
        def _safe_update_label(text):
            try:
                if progress_label and getattr(progress_label, 'winfo_exists', lambda: False)():
                    progress_label.config(text=text)
            except Exception:
                pass

        # First pass: fast substring search
        for i, path in enumerate(files):
            if checked >= limit:
                break
            try:
                if not os.path.isfile(path):
                    continue
                content = self.get_file_content_cached(path)
                if not content:
                    continue
                lower = content.lower()
                pos = lower.find(q)
                if pos != -1:
                    snippet = self.snippet_around(content, pos)
                    matches.append({'path': path, 'snippet': snippet, 'pos': pos})
            except Exception:
                pass
            checked += 1
            if progress_label:
                self.root.after(0, lambda txt=f"Scanned {checked}/{min(total,limit)} files...": _safe_update_label(txt))

        # If semantic requested and API key exists, run AI-based relevance checks
        if semantic:
            if not getattr(self, 'api_key', None):
                # Can't do semantic without API key; inform user and return substring results
                if progress_label:
                    self.root.after(0, lambda txt="Semantic search requires an API key. Using text-only results.": _safe_update_label(txt))
                return matches

            # If we already have matches, we may still augment them by confirming via AI
            try:
                from gemini_ai_helper import GeminiAI
                ai = GeminiAI(self.api_key)
            except Exception:
                if progress_label:
                    self.root.after(0, lambda txt="AI client unavailable; using text-only results.": _safe_update_label(txt))
                return matches

            # Limit AI checks to a smaller subset to avoid cost
            semantic_limit = 200
            checked = 0
            for path in files:
                if checked >= semantic_limit:
                    break
                if any(m['path'] == path for m in matches):
                    checked += 1
                    continue
                try:
                    content = self.get_file_content_cached(path, max_chars=5000)
                    if not content:
                        continue

                    # Build a small prompt asking whether the document is relevant
                    prompt = f"""Question: Does the following document mention or relate to '{query}'? Answer 'Yes' or 'No' and provide a one-line reason and, if possible, a short excerpt.

Document snippet:
{content[:1200]}

Answer concisely in the form: Yes/No - reason - excerpt"""
                    response = ai._model_generate(prompt)
                    if not response:
                        continue
                    lower = response.lower()
                    if 'yes' in lower.splitlines()[0] or lower.strip().startswith('yes') or lower.split(':')[0].strip() == 'yes':
                        # capture a short supporting excerpt if present
                        excerpt = ''
                        lines = response.splitlines()
                        for ln in lines:
                            if len(ln.strip()) > 20 and ln.lower().find(query.lower()) != -1:
                                excerpt = ln.strip()
                                break
                        snippet = excerpt or self.snippet_around(content, content.lower().find(query.lower()) if query.lower() in content.lower() else 0)
                        matches.append({'path': path, 'snippet': snippet, 'pos': None, 'semantic': True, 'reason': response})
                except Exception:
                    pass
                checked += 1
                if progress_label:
                        self.root.after(0, lambda txt=f"Semantic checked {checked}/{min(total,semantic_limit)} files...": _safe_update_label(txt))
        if progress_label:
            self.root.after(0, lambda txt=f"Found {len(matches)} matches": _safe_update_label(txt))
        return matches

    def show_search_results_modal(self, parent_modal, container_frame, results, progress_label):
        """Display checkbox list of results in the given container frame"""
        # Clear previous contents
        for w in container_frame.winfo_children():
            w.destroy()

        if not results:
            tk.Label(container_frame, text="No results found.", bg='white', font=('Segoe UI', 10)).pack(pady=10)
            return

        self._search_vars = {}

        for res in results:
            frame = tk.Frame(container_frame, bg='white')
            frame.pack(fill='x', padx=8, pady=6)
            var = tk.BooleanVar()
            chk = tk.Checkbutton(frame, variable=var, bg='white')
            chk.pack(side='left')
            self._search_vars[res['path']] = var
            lbl = tk.Label(frame, text=os.path.basename(res['path']), bg='white', fg='#0078d4', cursor='hand2', font=('Segoe UI', 9, 'bold'))
            lbl.pack(side='left', padx=(8, 10))
            lbl.bind('<Button-1>', lambda e, p=res['path']: messagebox.showinfo('File', p))
            snippet_lbl = tk.Label(frame, text=res['snippet'], bg='white', anchor='w', justify='left', wraplength=480, font=('Segoe UI', 9))
            snippet_lbl.pack(side='left', padx=(0, 8))

        # Bottom action buttons
        action_frame = tk.Frame(parent_modal)
        action_frame.pack(fill='x', padx=10, pady=8)
        compare_btn = tk.Button(action_frame, text='Compare Selected', bg='#0078d4', fg='white', relief='flat', padx=14, pady=6, command=lambda: self._on_compare_from_search(parent_modal))
        compare_btn.pack(side='left')

    def _on_compare_from_search(self, modal):
        selected = [p for p, var in getattr(self, '_search_vars', {}).items() if var.get()]
        if len(selected) < 2:
            messagebox.showwarning('Select files', 'Please select two or more files to compare')
            return
        # Use first two for now
        self.compare_selected_files(selected[:2])
        modal.destroy()

    def compare_selected_files(self, selected_paths):
        """Compare two files: produce difflib diff and optional Gemini AI comparison"""
        if len(selected_paths) < 2:
            messagebox.showwarning('Compare', 'Select at least two files')
            return
        a, b = selected_paths[0], selected_paths[1]
        content_a = self.get_file_content_cached(a, max_chars=200000)
        content_b = self.get_file_content_cached(b, max_chars=200000)

        # Prepare raw diff
        try:
            diff_lines = list(difflib.unified_diff(content_a.splitlines(), content_b.splitlines(), fromfile=os.path.basename(a), tofile=os.path.basename(b), lineterm=''))
            diff_text = '\n'.join(diff_lines)[:200000]
        except Exception as e:
            diff_text = f"Error computing diff: {str(e)}"

        # Attempt AI comparison if API key exists
        ai_summary = None
        if getattr(self, 'api_key', None):
            try:
                from gemini_ai_helper import GeminiAI
                ai = GeminiAI(self.api_key)
                prompt = f"Compare these two documents and list: 1) brief summary of each, 2) shared topics, 3) main differences, 4) recommended merge/next steps.\n\n--- FILE A: {os.path.basename(a)} ---\n{content_a[:15000]}\n\n--- FILE B: {os.path.basename(b)} ---\n{content_b[:15000]}\n\nProvide bullets and a short conclusion."
                response = ai.model.generate_content(prompt)
                ai_summary = response.text
            except Exception as e:
                ai_summary = f"AI comparison failed: {str(e)}"

        # Show comparison modal
        modal = tk.Toplevel(self.root)
        modal.title(f"Compare: {os.path.basename(a)} vs {os.path.basename(b)}")
        modal.geometry('800x600')
        modal.transient(self.root)
        modal.grab_set()

        # Tabs (simple): Diff on left, AI summary on right
        left = tk.Frame(modal)
        left.pack(side='left', fill='both', expand=True, padx=(8,4), pady=8)
        right = tk.Frame(modal)
        right.pack(side='right', fill='both', expand=True, padx=(4,8), pady=8)

        tk.Label(left, text='Diff (unified)', font=('Segoe UI', 10, 'bold')).pack(anchor='w')
        diff_scroll = tk.Scrollbar(left)
        diff_scroll.pack(side='right', fill='y')
        diff_text_widget = tk.Text(left, wrap='none', yscrollcommand=diff_scroll.set, font=('Consolas', 9))
        diff_text_widget.pack(fill='both', expand=True)
        diff_scroll.config(command=diff_text_widget.yview)
        diff_text_widget.insert('1.0', diff_text)
        diff_text_widget.config(state='disabled')

        tk.Label(right, text='AI Comparison', font=('Segoe UI', 10, 'bold')).pack(anchor='w')
        ai_scroll = tk.Scrollbar(right)
        ai_scroll.pack(side='right', fill='y')
        ai_widget = tk.Text(right, wrap='word', yscrollcommand=ai_scroll.set)
        ai_widget.pack(fill='both', expand=True)
        ai_scroll.config(command=ai_widget.yview)
        ai_widget.insert('1.0', ai_summary or 'No AI summary available (provide API key in Settings)')
        ai_widget.config(state='disabled')
    # ---------------- end Search & Compare ----------------

    def show_file_content_modal(self, refresh=False):
        """Open a modal showing the extracted text content of the currently selected file.
        Uses cached extraction when available; 'Refresh' will re-extract and update the cache."""
        path = self.current_selected_path
        if not path or not os.path.isfile(path):
            messagebox.showwarning("No file selected", "Please select a file to view its contents.")
            return

        if refresh and path in self.content_cache:
            try:
                del self.content_cache[path]
            except Exception:
                pass

        content = self.get_file_content_cached(path, max_chars=500000)
        if not content:
            content = "(No text content could be extracted.)"

        modal = tk.Toplevel(self.root)
        modal.title(f"File Content: {os.path.basename(path)}")
        modal.geometry("900x600")
        modal.transient(self.root)
        modal.grab_set()

        # Top action buttons
        top = tk.Frame(modal)
        top.pack(fill='x', padx=8, pady=8)
        refresh_btn = tk.Button(top, text="🔁 Refresh", font=('Segoe UI', 9), bg='#f0f0f0', relief='flat', cursor='hand2', command=lambda: self.show_file_content_modal(refresh=True))
        refresh_btn.pack(side='left', padx=(0,8))
        export_btn = tk.Button(top, text="💾 Export", font=('Segoe UI', 9), bg='#107c10', fg='white', relief='flat', cursor='hand2', command=lambda: self._export_text_content(content, path))
        export_btn.pack(side='left')
        close_btn = tk.Button(top, text="Close", font=('Segoe UI', 9), bg='#e0e0e0', relief='flat', cursor='hand2', command=modal.destroy)
        close_btn.pack(side='right')

        # Text area
        text_frame = tk.Frame(modal)
        text_frame.pack(fill='both', expand=True, padx=8, pady=(0,8))
        scroll = tk.Scrollbar(text_frame)
        scroll.pack(side='right', fill='y')
        text_widget = tk.Text(text_frame, wrap='word', yscrollcommand=scroll.set)
        text_widget.pack(fill='both', expand=True)
        scroll.config(command=text_widget.yview)
        text_widget.insert('1.0', content)
        text_widget.config(state='disabled')

    def _export_text_content(self, content, source_path):
        """Export the given text content to a .txt file"""
        default_name = os.path.splitext(os.path.basename(source_path))[0] + "_content.txt"
        file_path = filedialog.asksaveasfilename(defaultextension='.txt', initialfile=default_name, filetypes=[('Text files','*.txt'),('All files','*.*')], title='Export File Content')
        if not file_path:
            return
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(content)
            messagebox.showinfo('Exported', f'File content exported to:\n{file_path}')
        except Exception as e:
            messagebox.showerror('Export Error', f'Failed to export content:\n{str(e)}')

    def send_chat_message(self):
        """Send chat message about selected file"""
        if not self.api_key:
            messagebox.showwarning("API Key Required", "Please set your Gemini API key in Settings.")
            return
        
        message = self.chat_input.get().strip()
        if not message:
            return
        
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("No Selection", "Select a file/folder first")
            return
        
        self.chat_input.delete(0, 'end')
        
        current = self.chat_text.get('1.0', 'end').strip()
        if "Type your question below" in current:
            current = ""
        
        new = f"{current}\n\n{'='*50}\n🧑 You: {message}\n\n"
        self.update_text_widget(self.chat_text, new + "🤖 AI: Thinking...")
        self.root.update()
        
        def get_response():
            try:
                from gemini_ai_helper import GeminiAI
                if not hasattr(self, 'gemini_ai') or self.gemini_ai is None:
                    self.gemini_ai = GeminiAI(self.api_key)
                    item_id = selected[0]
                    values = self.tree.item(item_id)['values']
                    file_path = values[0]
                    file_type = 'file' if os.path.isfile(file_path) else 'folder'
                    self.gemini_ai.start_chat(file_path, file_type)
                
                response = self.gemini_ai.send_message(message)
                final = f"{current}\n\n{'='*50}\n🧑 You: {message}\n\n🤖 AI: {response}\n"
                self.root.after(0, lambda: self.update_text_widget(self.chat_text, final))
                self.root.after(0, lambda: self.chat_text.see('end'))
            except Exception as e:
                error = f"{current}\n\n{'='*50}\n🧑 You: {message}\n\n🤖 AI: ❌ Error: {str(e)}\n"
                self.root.after(0, lambda: self.update_text_widget(self.chat_text, error))
        
        thread = threading.Thread(target=get_response)
        thread.daemon = True
        thread.start()

if __name__ == "__main__":
    root = tk.Tk()
    app = FileBrowserApp(root)
    root.mainloop()