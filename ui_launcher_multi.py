
#!/usr/bin/env python3
import os
import sys
import threading
import subprocess
import queue
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

# --- Utilities ---
class ProcRunner:
    """Run a process and stream its stdout/stderr into a Tk text widget."""
    def __init__(self, cmd, cwd=None, env=None):
        self.cmd = cmd
        self.cwd = cwd
        self.env = env
        self.proc = None
        self.q = queue.Queue()
        self.alive = False

    def start(self):
        if self.proc and self.alive:
            return
        self.proc = subprocess.Popen(
            self.cmd, cwd=self.cwd, env=self.env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1
        )
        self.alive = True
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        try:
            for line in self.proc.stdout:
                self.q.put(line)
        except Exception:
            pass
        finally:
            self.alive = False

    def stop(self):
        if self.proc and self.alive:
            try:
                self.proc.terminate()
            except Exception:
                pass
            try:
                self.proc.wait(timeout=3)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        self.alive = False

    def poll_lines(self):
        lines = []
        try:
            while True:
                lines.append(self.q.get_nowait())
        except queue.Empty:
            pass
        return lines

class LogPane(ttk.Frame):
    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.text = tk.Text(self, height=14, wrap='word', state='disabled', bg='#111', fg='#0f0')
        self.text.pack(fill='both', expand=True)
        self.scroll = ttk.Scrollbar(self, command=self.text.yview)
        self.text['yscrollcommand'] = self.scroll.set
        self.scroll.pack(side='right', fill='y')

    def append(self, s):
        self.text.configure(state='normal')
        self.text.insert('end', s)
        self.text.see('end')
        self.text.configure(state='disabled')

    def clear(self):
        self.text.configure(state='normal')
        self.text.delete('1.0', 'end')
        self.text.configure(state='disabled')

class PathPicker(ttk.Frame):
    def __init__(self, master, label, default_value='', filetypes=(("Python", "*.py"), ("All", "*"))):
        super().__init__(master)
        ttk.Label(self, text=label).pack(side='left')
        self.var = tk.StringVar(value=default_value)
        self.entry = ttk.Entry(self, textvariable=self.var, width=50)
        self.entry.pack(side='left', padx=5)
        ttk.Button(self, text='Browse', command=lambda: self._browse(filetypes)).pack(side='left')

    def _browse(self, ftypes):
        path = filedialog.askopenfilename(filetypes=ftypes)
        if path:
            self.var.set(path)

    def get(self):
        return self.var.get().strip()

# --- Client Session ---
class ClientSession(ttk.Frame):
    def __init__(self, master, get_client_path, default_host, default_port, default_cafile, suggest_username, default_pin):
        super().__init__(master)
        self.get_client_path = get_client_path
        # Vars
        self.host = tk.StringVar(value=default_host)
        self.port = tk.StringVar(value=default_port)
        self.cafile = tk.StringVar(value=default_cafile)
        self.username = tk.StringVar(value=suggest_username)
        self.pin_cli = tk.StringVar(value=default_pin)
        self.auto_fill = tk.BooleanVar(value=True)
        self.input_line = tk.StringVar(value='x')
        self.status = tk.StringVar(value='Stopped')  # Running/Stopped
        # Runner state
        self.client_runner = None
        self.client_proc = None
        # UI layout
        self._build()

    def _build(self):
        top = ttk.Frame(self)
        top.pack(fill='x', padx=8, pady=6)

        ttk.Label(top, text='Host').grid(row=0, column=0, sticky='w')
        ttk.Entry(top, textvariable=self.host, width=18).grid(row=0, column=1)
        ttk.Label(top, text='Port').grid(row=0, column=2, sticky='w')
        ttk.Entry(top, textvariable=self.port, width=8).grid(row=0, column=3)
        ttk.Label(top, text='CA').grid(row=0, column=4, sticky='w')
        ttk.Entry(top, textvariable=self.cafile, width=30).grid(row=0, column=5)
        ttk.Label(top, text='Status').grid(row=0, column=6, sticky='w')
        ttk.Label(top, textvariable=self.status, foreground='#08f').grid(row=0, column=7, sticky='w')

        ttk.Label(top, text='Username').grid(row=1, column=0, sticky='w')
        ttk.Entry(top, textvariable=self.username, width=18).grid(row=1, column=1)
        ttk.Label(top, text='PIN').grid(row=1, column=2, sticky='w')
        ttk.Entry(top, textvariable=self.pin_cli, width=8).grid(row=1, column=3)
        ttk.Checkbutton(top, text='Auto-fill', variable=self.auto_fill).grid(row=1, column=4, sticky='w')

        btns = ttk.Frame(top)
        btns.grid(row=1, column=5, columnspan=3, sticky='w')
        ttk.Button(btns, text='Start', command=self.start_client).pack(side='left')
        ttk.Button(btns, text='Stop', command=self.stop_client).pack(side='left', padx=5)

        # Send / Buzz / Answer controls
        ttk.Button(btns, text='Send Line', command=self.send_line).pack(side='left', padx=5)
        entry = ttk.Entry(btns, textvariable=self.input_line, width=24)
        entry.pack(side='left')

        # NEW: bind Return (Enter) keys to Send Line
        entry.bind('<Return>', lambda e: self.send_line())
        entry.bind('<KP_Enter>', lambda e: self.send_line())

        # NEW: One-click Buzz / Answer buttons
        actions = ttk.Frame(top)
        actions.grid(row=2, column=0, columnspan=8, sticky='w', pady=4)
        ttk.Button(actions, text='Buzz', command=lambda: self._send_literal('x')).pack(side='left', padx=5)
        ttk.Button(actions, text='Answer A', command=lambda: self._send_literal('a')).pack(side='left')
        ttk.Button(actions, text='Answer B', command=lambda: self._send_literal('b')).pack(side='left')
        ttk.Button(actions, text='Answer C', command=lambda: self._send_literal('c')).pack(side='left')
        ttk.Button(actions, text='Answer D', command=lambda: self._send_literal('d')).pack(side='left')

        self.log = LogPane(self)
        self.log.pack(fill='both', expand=True, padx=8, pady=6)

    def start_client(self):
        path = self.get_client_path()
        if not os.path.exists(path):
            messagebox.showerror('Error', f'client.py not found: {path}')
            return
        if self.client_runner and self.client_runner.alive:
            messagebox.showinfo('Client', 'Client is already running.')
            return

        project_dir = os.path.dirname(os.path.abspath(path))
        cafile_abs = os.path.abspath(self.cafile.get())
        cmd = [sys.executable, '-u', path, self.host.get(), self.port.get(), '--cafile', cafile_abs]
        self.log.clear()
        self.log.append('> ' + ' '.join(cmd) + '\n')

        issues = []
        if not os.path.exists(cafile_abs):
            issues.append(f'CA file not found: {cafile_abs}')
        if issues:
            for i in issues:
                self.log.append('[ERROR] ' + i + '\n')
            messagebox.showerror('Client start failed', 'Missing files. See the Client log.')
            return

        env = dict(os.environ)
        env['PYTHONUNBUFFERED'] = '1'

        self.client_proc = subprocess.Popen(
            cmd, cwd=project_dir, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1
        )
        self.client_runner = ProcRunner(cmd)
        self.client_runner.proc = self.client_proc
        self.client_runner.alive = True
        threading.Thread(target=self.client_runner._pump, daemon=True).start()

        self.status.set('Running')

        def watchdog():
            time.sleep(1.5)
            if self.client_runner and not self.client_runner.alive:
                self.log.append('[ERROR] Client exited immediately. Check the log above.\n')
                messagebox.showerror('Client', 'Client exited immediately. Common causes: wrong Host/Port or CA file.')
                self.status.set('Stopped')
        threading.Thread(target=watchdog, daemon=True).start()

        if self.auto_fill.get():
            def feeder():
                try:
                    time.sleep(0.5)
                    self.client_proc.stdin.write(self.username.get() + '\n'); self.client_proc.stdin.flush()
                    time.sleep(0.2)
                    self.client_proc.stdin.write(self.pin_cli.get() + '\n'); self.client_proc.stdin.flush()
                except Exception:
                    pass
            threading.Thread(target=feeder, daemon=True).start()

    def stop_client(self):
        if self.client_runner:
            self.client_runner.stop()
            self.log.append('[INFO] Client stopped.\n')
            self.status.set('Stopped')

    def send_line(self):
        try:
            if self.client_proc and self.client_runner and self.client_runner.alive:
                s = self.input_line.get() + '\n'
                self.client_proc.stdin.write(s)
                self.client_proc.stdin.flush()
        except Exception:
            pass

    # NEW: direct send helper (Buzz/Answer buttons)
    def _send_literal(self, s: str):
        try:
            if self.client_proc and self.client_runner and self.client_runner.alive:
                self.client_proc.stdin.write(s + '\n')
                self.client_proc.stdin.flush()
        except Exception:
            pass

# --- Main App ---
class QuizUIMulti(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('TLS Online Quiz - Multi-Client Launcher')
        self.geometry('1180x860')
        style = ttk.Style(self); style.theme_use('clam')
        self.nb = ttk.Notebook(self); self.nb.pack(fill='both', expand=True)
        self.server_tab = ttk.Frame(self.nb)
        self.gateway_tab = ttk.Frame(self.nb)
        self.clients_tab = ttk.Frame(self.nb)
        self.admin_tab = ttk.Frame(self.nb)
        self.nb.add(self.server_tab, text='Server')
        self.nb.add(self.gateway_tab, text='Gateway')
        self.nb.add(self.clients_tab, text='Clients (Multi)')
        self.nb.add(self.admin_tab, text='Admin')

        self._build_server()
        self._build_gateway()
        self._build_clients()
        self._build_admin()
        self.after(100, self._poll_logs)

    # --- Server ---
    def _build_server(self):
        frm = self.server_tab
        top = ttk.Frame(frm); top.pack(fill='x', padx=10, pady=10)
        self.server_path = PathPicker(top, 'server.py:', 'server.py'); self.server_path.pack(side='top', anchor='w', pady=2)
        self.server_ip = tk.StringVar(value='127.0.0.1')
        self.server_port = tk.StringVar(value='9100')
        self.server_cert = tk.StringVar(value='server.crt')
        self.server_key = tk.StringVar(value='server.key')
        grid = ttk.Frame(top); grid.pack(fill='x', pady=5)
        ttk.Label(grid, text='IP').grid(row=0, column=0, sticky='w'); ttk.Entry(grid, textvariable=self.server_ip, width=18).grid(row=0, column=1)
        ttk.Label(grid, text='Port').grid(row=0, column=2, sticky='w'); ttk.Entry(grid, textvariable=self.server_port, width=10).grid(row=0, column=3)
        ttk.Label(grid, text='Cert').grid(row=1, column=0, sticky='w'); ttk.Entry(grid, textvariable=self.server_cert, width=25).grid(row=1, column=1)
        ttk.Label(grid, text='Key').grid(row=1, column=2, sticky='w'); ttk.Entry(grid, textvariable=self.server_key, width=25).grid(row=1, column=3)
        btns = ttk.Frame(top); btns.pack(fill='x', pady=5)
        self.server_runner = None
        ttk.Button(btns, text='Start Server', command=self.start_server).pack(side='left')
        ttk.Button(btns, text='Stop Server', command=self.stop_server).pack(side='left', padx=5)
        self.server_log = LogPane(frm); self.server_log.pack(fill='both', expand=True, padx=10, pady=10)

    def start_server(self):
        path = self.server_path.get()
        if not os.path.exists(path):
            messagebox.showerror('Error', f'server.py not found: {path}'); return
        cmd = [sys.executable, path, self.server_ip.get(), self.server_port.get(),
               '--cert', self.server_cert.get(), '--key', self.server_key.get()]
        self.server_log.clear(); self.server_log.append('> ' + ' '.join(cmd) + '\n')
        self.server_runner = ProcRunner(cmd); self.server_runner.start()

    def stop_server(self):
        if self.server_runner:
            self.server_runner.stop(); self.server_log.append('[INFO] Server stopped.\n')

    # --- Gateway ---
    def _build_gateway(self):
        frm = self.gateway_tab
        top = ttk.Frame(frm); top.pack(fill='x', padx=10, pady=10)
        self.gateway_path = PathPicker(top, 'auth_gateway.py:', 'auth_gateway.py'); self.gateway_path.pack(side='top', anchor='w', pady=2)
        self.listen_ip = tk.StringVar(value='127.0.0.1')
        self.listen_port = tk.StringVar(value='6000')
        self.backend = tk.StringVar(value='127.0.0.1:9100')
        self.pin = tk.StringVar(value='1234')
        self.listen_cert = tk.StringVar(value='gateway.crt')
        self.listen_key = tk.StringVar(value='gateway.key')
        self.backend_ca = tk.StringVar(value='server.crt')
        self.backend_sni = tk.StringVar(value='localhost')
        grid = ttk.Frame(top); grid.pack(fill='x', pady=5)
        labels = ['Listen IP','Listen Port','Backend host:port','Room PIN','Listen Cert','Listen Key','Backend CA','Backend SNI']
        vars_ = [self.listen_ip,self.listen_port,self.backend,self.pin,self.listen_cert,self.listen_key,self.backend_ca,self.backend_sni]
        widths = [18,8,25,10,25,25,25,20]
        for i,(lab,var,w) in enumerate(zip(labels,vars_,widths)):
            ttk.Label(grid, text=lab).grid(row=i//2, column=(i%2)*2, sticky='w')
            ttk.Entry(grid, textvariable=var, width=w).grid(row=i//2, column=(i%2)*2+1, sticky='w')
        btns = ttk.Frame(top); btns.pack(fill='x', pady=5)
        self.gateway_runner = None
        ttk.Button(btns, text='Start Gateway', command=self.start_gateway).pack(side='left')
        ttk.Button(btns, text='Stop Gateway', command=self.stop_gateway).pack(side='left', padx=5)
        ttk.Button(btns, text='Check Port', command=self.check_gateway_port).pack(side='left', padx=5)
        ttk.Button(btns, text='Free Port', command=self.free_gateway_port).pack(side='left', padx=5)
        self.gateway_log = LogPane(frm); self.gateway_log.pack(fill='both', expand=True, padx=10, pady=10)

    def start_gateway(self):
        path = self.gateway_path.get()
        if not os.path.exists(path):
            messagebox.showerror('Error', f'auth_gateway.py not found: {path}'); return
        if self.gateway_runner and self.gateway_runner.alive:
            messagebox.showinfo('Gateway', 'Gateway is already running.'); return
        cmd = [sys.executable, path, self.listen_ip.get(), self.listen_port.get(),
               '--backend', self.backend.get(), '--pin', self.pin.get(),
               '--listen-cert', self.listen_cert.get(), '--listen-key', self.listen_key.get(),
               '--backend-ca', self.backend_ca.get(), '--backend-sni', self.backend_sni.get()]
        self.gateway_log.clear(); self.gateway_log.append('> ' + ' '.join(cmd) + '\n')
        issues = []
        for f in (self.listen_cert.get(), self.listen_key.get(), self.backend_ca.get()):
            if not os.path.exists(f): issues.append(f)
        if issues:
            for f in issues: self.gateway_log.append(f'[ERROR] missing file: {f}\n')
            messagebox.showerror('Gateway start failed', 'Missing TLS files. See the Gateway log.'); return
        port = self.listen_port.get().strip()
        if port.isdigit():
            try:
                out = subprocess.check_output(['lsof','-i',f'TCP:{port}','-t'], text=True)
                pids = [p.strip() for p in out.splitlines() if p.strip().isdigit()]
                if pids:
                    self.gateway_log.append(f'[WARN] Port {port} is in use by PIDs: {", ".join(pids)}\n')
                    messagebox.showwarning('Port busy', f'Port {port} is in use. Use "Free Port" or change port.'); return
            except subprocess.CalledProcessError:
                pass
            except Exception as e:
                self.gateway_log.append(f'[WARN] Could not check port {port}: {e}\n')
        self.gateway_runner = ProcRunner(cmd); self.gateway_runner.start()
        def watchdog():
            time.sleep(1.5)
            if self.gateway_runner and not self.gateway_runner.alive:
                self.gateway_log.append('[ERROR] Gateway exited immediately. Check the log above.\n')
                messagebox.showerror('Gateway', 'Gateway exited immediately. Often this means the port was busy or TLS files are invalid.')
        threading.Thread(target=watchdog, daemon=True).start()

    def stop_gateway(self):
        if self.gateway_runner:
            self.gateway_runner.stop(); self.gateway_log.append('[INFO] Gateway stopped.\n')

    def check_gateway_port(self):
        port = self.listen_port.get().strip()
        if not port.isdigit(): messagebox.showerror('Error', f'Invalid port: {port}'); return
        try:
            out = subprocess.check_output(['lsof','-i',f'TCP:{port}'], text=True)
            if out.strip():
                self.gateway_log.append('=== Processes using the port ===\n'); self.gateway_log.append(out+'\n')
            else:
                self.gateway_log.append('No process is using the port.\n')
        except subprocess.CalledProcessError:
            self.gateway_log.append('No process is using the port.\n')
        except Exception as e:
            messagebox.showerror('Error', f'Check port failed: {e}')

    def free_gateway_port(self):
        port = self.listen_port.get().strip()
        if not port.isdigit(): messagebox.showerror('Error', f'Invalid port: {port}'); return
        try:
            out = subprocess.check_output(['lsof','-i',f'TCP:{port}','-t'], text=True)
            pids = [p.strip() for p in out.splitlines() if p.strip().isdigit()]
            if not pids:
                self.gateway_log.append('No process to kill for this port.\n'); return
            self.gateway_log.append(f'Attempting to terminate PIDs: {", ".join(pids)}\n')
            for pid in pids:
                try: subprocess.run(['kill','-TERM',pid], check=False)
                except Exception: pass
            time.sleep(1.0)
            out2 = subprocess.run(['lsof','-i',f'TCP:{port}','-t'], capture_output=True, text=True)
            pids2 = [p.strip() for p in out2.stdout.splitlines() if p.strip().isdigit()]
            if pids2:
                self.gateway_log.append(f'Force killing PIDs: {", ".join(pids2)}\n')
                for pid in pids2:
                    try: subprocess.run(['kill','-KILL',pid], check=False)
                    except Exception: pass
            self.gateway_log.append('Port freed.\n')
        except subprocess.CalledProcessError:
            self.gateway_log.append('No process to kill for this port.\n')
        except Exception as e:
            messagebox.showerror('Error', f'Free port failed: {e}')

    # --- Clients (Multi) ---
    def _build_clients(self):
        frm = self.clients_tab
        top = ttk.Frame(frm); top.pack(fill='x', padx=10, pady=10)
        self.client_path_picker = PathPicker(top, 'client.py:', 'client.py'); self.client_path_picker.pack(side='left', padx=5)
        ttk.Button(top, text='Add Client', command=self.add_client).pack(side='left', padx=5)
        ttk.Button(top, text='Remove All', command=self.remove_all_clients).pack(side='left', padx=5)
        ttk.Label(top, text='Tip: Use unique usernames per client (e.g., user01, user02, user03).').pack(side='left', padx=10)

        # Scrollable area for sessions
        container = ttk.Frame(frm); container.pack(fill='both', expand=True)
        self.canvas = tk.Canvas(container)
        self.scroll = ttk.Scrollbar(container, orient='vertical', command=self.canvas.yview)
        self.sessions_frame = ttk.Frame(self.canvas)
        self.sessions_frame.bind('<Configure>', lambda e: self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.create_window((0,0), window=self.sessions_frame, anchor='nw')
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.pack(side='left', fill='both', expand=True)
        self.scroll.pack(side='right', fill='y')

        self.client_sessions = []
        self._username_counter = 1

    def get_client_path(self):
        return self.client_path_picker.get()

    def suggest_username(self):
        name = f'user{self._username_counter:02d}'
        self._username_counter += 1
        return name

    def add_client(self):
        sess = ClientSession(
            self.sessions_frame,
            get_client_path=self.get_client_path,
            default_host='localhost',
            default_port='6000',
            default_cafile='gateway.crt',
            suggest_username=self.suggest_username(),
            default_pin='1234'
        )
        sess.pack(fill='x', padx=8, pady=8)
        self.client_sessions.append(sess)

    def remove_all_clients(self):
        for s in self.client_sessions:
            try: s.stop_client()
            except Exception: pass
            try: s.destroy()
            except Exception: pass
        self.client_sessions.clear()

    # --- Admin ---
    def _build_admin(self):
        frm = self.admin_tab
        top = ttk.Frame(frm); top.pack(fill='x', padx=10, pady=10)
        ttk.Label(top, text='Admin reads quiz_log.txt and leaderboard.txt produced by your code.').pack(anchor='w')
        btns = ttk.Frame(top); btns.pack(fill='x', pady=5)
        ttk.Button(btns, text='Show Active Players', command=self.show_active).pack(side='left')
        ttk.Button(btns, text='Show Leaderboard', command=self.show_scores).pack(side='left', padx=5)
        ttk.Button(btns, text='Show Activity Log', command=self.show_log).pack(side='left', padx=5)
        self.admin_log = LogPane(frm); self.admin_log.pack(fill='both', expand=True, padx=10, pady=10)

    def _compute_active(self, path):
        import re
        JOIN_RE  = re.compile(r'^\[JOIN\]\s*Player\s+\d+\s*=\s*(?P<user>.+?)(?:\s+connected.*|)$')
        LEAVE_RE = re.compile(r'^\[LEAVE\]\s*Player\s+\d+\s*=\s*(?P<user>.+?)\s*$')
        if not os.path.exists(path): return []
        seen_order = []; present = set()
        with open(path,'r') as f:
            for raw in f:
                raw = raw.strip()
                m = JOIN_RE.match(raw)
                if m:
                    u = m.group('user').strip()
                    if u in present:
                        seen_order = [x for x in seen_order if x != u]
                    present.add(u); seen_order.append(u)
                    continue
                m = LEAVE_RE.match(raw)
                if m:
                    u = m.group('user').strip()
                    if u in present:
                        present.remove(u)
                        seen_order = [x for x in seen_order if x != u]
        return seen_order

    def show_active(self):
        users = self._compute_active('quiz_log.txt')
        self.admin_log.clear()
        if not users:
            self.admin_log.append('No active players at the moment.\n'); return
        self.admin_log.append('=== Active Players (Usernames) ===\n')
        for u in users: self.admin_log.append(u+'\n')

    def show_scores(self):
        path = 'leaderboard.txt'
        self.admin_log.clear()
        if not os.path.exists(path):
            self.admin_log.append('No scores recorded yet.\n'); return
        rows = []
        with open(path,'r') as f:
            for line in f:
                line = line.strip()
                if not line or ',' not in line: continue
                name, score = line.split(',',1)
                try: rows.append((name.strip(), int(score.strip())))
                except ValueError: continue
        rows.sort(key=lambda x: x[1], reverse=True)
        if not rows:
            self.admin_log.append('No scores recorded yet.\n'); return
        self.admin_log.append('=== Scores (Leaderboard) ===\n')
        for n, sc in rows: self.admin_log.append(f'{n}: {sc}\n')

    def show_log(self):
        path = 'quiz_log.txt'
        self.admin_log.clear()
        if not os.path.exists(path):
            self.admin_log.append('No activity log yet.\n'); return
        self.admin_log.append('=== Raw Activity Log ===\n')
        with open(path,'r') as f:
            for line in f: self.admin_log.append(line)

    # --- Poll logs ---
    def _poll_logs(self):
        # Server & Gateway
        for runner, pane in [(getattr(self,'server_runner',None), getattr(self,'server_log',None)),
                             (getattr(self,'gateway_runner',None), getattr(self,'gateway_log',None))]:
            if runner and pane:
                for ln in runner.poll_lines(): pane.append(ln)
        # Clients
        for s in getattr(self,'client_sessions',[]):
            if s.client_runner:
                for ln in s.client_runner.poll_lines(): s.log.append(ln)
        self.after(100, self._poll_logs)

if __name__ == '__main__':
    app = QuizUIMulti()
    app.mainloop()
