#!/usr/bin/env python3
"""OrgLite GUI - standard-library Tkinter Org-mode task manager."""
import datetime as dt
import json
import re
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path

STATES = ('TODO', 'NEXT', 'WAIT', 'DONE')
HEADING = re.compile(r'^(\*+)\s+(.*)$')
TAGS = re.compile(r'\s+(:[\w@#%+\-]+(?::[\w@#%+\-]+)*:)\s*$')
DATE = re.compile(r'^\s*(SCHEDULED|DEADLINE):\s*[<\[]([0-9]{4}-[0-9]{2}-[0-9]{2})[^>\]]*[>\]]', re.I)
KEYWORD = re.compile(r'^([A-Z][A-Z0-9_-]*)\s+(.*)$')
PRIORITY = re.compile(r'^(\[#[A-Z0-9]\])\s+(.*)$')

def node(title='Nieuwe taak'):
    return dict(title=title, status='TODO', tags=[], children=[], body=[], org_keyword='TODO', priority='')

def parse_org(text):
    roots, stack, preamble = [], [], []
    known = set(STATES)
    for line in text.splitlines():
        m = re.match(r'^#\+(?:SEQ_)?(?:TYP_)?TODO:\s*(.*)', line, re.I)
        if m:
            known.update(re.findall(r'[A-Z][A-Z0-9_-]*', m.group(1)))
        h = HEADING.match(line)
        if not h:
            (stack[-1][1]['body'] if stack else preamble).append(line)
            continue
        depth, heading = len(h.group(1)), h.group(2)
        t = TAGS.search(heading)
        tags = t.group(1).strip(':').split(':') if t else []
        rest = heading[:t.start()].rstrip() if t else heading
        k = KEYWORD.match(rest)
        keyword = k.group(1) if k and k.group(1) in known else None
        if keyword: rest = k.group(2)
        p = PRIORITY.match(rest)
        priority = p.group(1) if p else ''
        if p: rest = p.group(2)
        n = node(rest)
        n.update(status=keyword if keyword in STATES else 'TODO', tags=tags,
                 org_keyword=keyword, priority=priority, original_heading=heading)
        n['original_fields'] = [n['title'], n['status'], list(tags), keyword, priority]
        while stack and stack[-1][0] >= depth: stack.pop()
        (stack[-1][1]['children'] if stack else roots).append(n)
        stack.append((depth, n))
    return roots, preamble

def export_org(nodes, level=1):
    out = []
    for n in nodes:
        keyword = n.get('org_keyword')
        fields = [n['title'], n['status'], n.get('tags', []), keyword, n.get('priority', '')]
        if n.get('original_fields') == fields:
            heading = n['original_heading']
        else:
            label = n['status'] if n['status'] != 'TODO' else (keyword or 'TODO')
            heading = ' '.join(x for x in (label, n.get('priority', ''), n['title']) if x)
            if n.get('tags'): heading += ' :' + ':'.join(n['tags']) + ':'
        out.append('*' * level + ' ' + heading)
        out.extend(n.get('body', []))
        out.extend(export_org(n.get('children', []), level + 1))
    return out

def get_date(n, kind):
    for line in n.get('body', []):
        m = DATE.match(line)
        if m and m.group(1).upper() == kind:
            try: return dt.date.fromisoformat(m.group(2)).isoformat()
            except ValueError: pass
    return ''

def set_date(n, kind, value):
    if value: dt.date.fromisoformat(value)
    body = n.setdefault('body', [])
    indices = [i for i, line in enumerate(body) if (m := DATE.match(line)) and m.group(1).upper() == kind]
    if indices:
        if value:
            i = indices[0]
            m = DATE.match(body[i])
            body[i] = body[i][:m.start(2)] + value + body[i][m.end(2):]
        else:
            for i in reversed(indices): body.pop(i)
    elif value:
        body.insert(0, f'{kind}: <{value} {dt.date.fromisoformat(value).strftime("%a")}>')

def walk(nodes, parent=None):
    for i, n in enumerate(nodes):
        yield n, nodes, i, parent
        yield from walk(n.get('children', []), n)

class OrgLite(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('OrgLite GUI')
        self.geometry('1100x700')
        self.minsize(750, 480)
        self.path = None
        self.roots, self.preamble = [], []
        self.selected = None
        self.dirty = False
        self.updating = False
        self.filter_var = tk.StringVar(value='ALL')
        self.title_var = tk.StringVar()
        self.status_var = tk.StringVar(value='TODO')
        self.tags_var = tk.StringVar()
        self.schedule_var = tk.StringVar()
        self.deadline_var = tk.StringVar()
        self.build()
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.bind('<Control-s>', lambda e: self.save())
        self.bind('<Control-o>', lambda e: self.open_file())
        self.bind('<Control-n>', lambda e: self.add(False))
        self.bind('<F2>', lambda e: self.title_entry.focus_set())
        self.refresh()

    def build(self):
        menu = tk.Menu(self)
        fm = tk.Menu(menu, tearoff=False)
        for label, fn in [('Nieuw bestand', self.new_file), ('Openen...', self.open_file), ('Opslaan', self.save), ('Opslaan als...', self.save_as), ('Afsluiten', self.close)]:
            fm.add_command(label=label, command=fn)
        menu.add_cascade(label='Bestand', menu=fm)
        self.config(menu=menu)
        bar = ttk.Frame(self, padding=7)
        bar.pack(fill='x')
        for label, fn in [('Openen', self.open_file), ('Opslaan', self.save), ('+ Taak', lambda: self.add(False)), ('+ Subtaak', lambda: self.add(True)), ('Verwijderen', self.delete), ('Inspringen', self.indent), ('Uitspringen', self.outdent), ('Omhoog', lambda: self.move(-1)), ('Omlaag', lambda: self.move(1))]:
            ttk.Button(bar, text=label, command=fn).pack(side='left', padx=2)
        for status in ('TODO', 'DONE'):
            ttk.Button(bar, text='→ ' + status, command=lambda value=status: self.quick_status(value)).pack(side='left', padx=2)
        filterbar = ttk.Frame(self, padding=(9, 0, 9, 6))
        filterbar.pack(fill='x')
        ttk.Label(filterbar, text='Filter:').pack(side='left')
        f = ttk.Combobox(filterbar, textvariable=self.filter_var, values=('ALL', 'TODO', 'NEXT', 'WAIT', 'DONE', 'OVERDUE'), state='readonly', width=13)
        f.pack(side='left', padx=8)
        f.bind('<<ComboboxSelected>>', lambda e: self.refresh())
        self.count_label = ttk.Label(filterbar)
        self.count_label.pack(side='right')
        paned = ttk.Panedwindow(self, orient='horizontal')
        paned.pack(fill='both', expand=True, padx=9, pady=(0, 8))
        left = ttk.Frame(paned)
        right = ttk.Frame(paned, padding=10)
        paned.add(left, weight=3)
        paned.add(right, weight=2)
        self.tree = ttk.Treeview(left, columns=('status', 'scheduled', 'deadline', 'tags'), show='tree headings', selectmode='browse')
        self.tree.heading('#0', text='Taak')
        self.tree.column('#0', width=280, minwidth=140)
        for col, label, width in [('status', 'Status', 65), ('scheduled', 'Planning', 90), ('deadline', 'Deadline', 90), ('tags', 'Tags', 120)]:
            self.tree.heading(col, text=label)
            self.tree.column(col, width=width, minwidth=55)
        scroll = ttk.Scrollbar(left, orient='vertical', command=self.tree.yview)
        hscroll = ttk.Scrollbar(left, orient='horizontal', command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll.set, xscrollcommand=hscroll.set)
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.tree.grid(row=0, column=0, sticky='nsew')
        scroll.grid(row=0, column=1, sticky='ns')
        hscroll.grid(row=1, column=0, sticky='ew')
        self.tree.bind('<<TreeviewSelect>>', self.on_select)
        self.tree.bind('<Delete>', lambda e: self.delete())
        self.tree.bind('<Tab>', self.tab_indent)
        self.tree.bind('<Shift-Tab>', self.tab_outdent)
        self.tree.bind('<ISO_Left_Tab>', self.tab_outdent)
        ttk.Label(right, text='Taakdetails', font=('TkDefaultFont', 12, 'bold')).pack(anchor='w', pady=(0, 10))
        form = ttk.Frame(right)
        form.pack(fill='x')
        for row, (label, var) in enumerate([('Titel', self.title_var), ('Status', self.status_var), ('Tags (komma)', self.tags_var), ('SCHEDULED', self.schedule_var), ('DEADLINE', self.deadline_var)]):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky='w', pady=5)
            if label == 'Status':
                field = ttk.Combobox(form, textvariable=var, values=STATES, state='readonly')
            else:
                field = ttk.Entry(form, textvariable=var)
            field.grid(row=row, column=1, sticky='ew', padx=(8, 0), pady=5)
            if label == 'Titel': self.title_entry = field
        form.columnconfigure(1, weight=1)
        ttk.Label(right, text='Datums: JJJJ-MM-DD (leeg = verwijderen)').pack(anchor='w', pady=(4, 10))
        ttk.Label(right, text='Notities / Org-mode body').pack(anchor='w')
        self.notes = tk.Text(right, height=14, wrap='word', undo=True)
        self.notes.pack(fill='both', expand=True, pady=5)
        self.notes.configure(state='normal', takefocus=True)
        self.notes.bind('<<Modified>>', self.notes_modified)
        ttk.Button(right, text='Wijzigingen toepassen', command=self.apply).pack(anchor='e', pady=5)
        self.info = ttk.Label(self, text='Klaar', relief='sunken', anchor='w', padding=5)
        self.info.pack(fill='x')

    def notes_modified(self, event=None):
        if self.notes.edit_modified():
            self.notes.edit_modified(False)
            if self.selected is not None and not self.updating:
                self.mark()

    def mark(self):
        self.dirty = True
        self.title_window()

    def title_window(self):
        self.title('OrgLite GUI | ' + (str(self.path) if self.path else 'Nieuw bestand') + (' *' if self.dirty else ''))

    def locate(self, n):
        return next((e for e in walk(self.roots) if e[0] is n), None)

    def matches(self, n):
        f = self.filter_var.get()
        if f == 'ALL': return True
        if f == 'OVERDUE':
            d = get_date(n, 'DEADLINE')
            return bool(d and d < dt.date.today().isoformat() and n.get('status') != 'DONE')
        return n.get('status') == f or (f == 'NEXT' and n.get('org_keyword') == 'NEXT')

    def refresh(self, select=None):
        if select is not None: self.selected = select
        expanded = {self.tree.item(i, 'text') for i in self.tree.get_children('') if self.tree.item(i, 'open')}
        self.tree.delete(*self.tree.get_children())
        self.lookup = {}
        colors = ('#925400', '#167347', '#145DA0', '#7945A8', '#286F78', '#9B3F58')
        for index, color in enumerate(colors):
            self.tree.tag_configure(f'level{index}', foreground=color)
        def insert(nodes, parent='', depth=1):
            for n in nodes:
                match = self.matches(n)
                descendants = self.filter_var.get() != 'ALL' and any(self.matches(x) for x, *_ in walk(n.get('children', [])))
                if not match and not descendants: continue
                iid = str(id(n))
                self.lookup[iid] = n
                self.tree.insert(parent, 'end', iid=iid, text=n['title'], values=(n.get('status', 'TODO'), get_date(n, 'SCHEDULED'), get_date(n, 'DEADLINE'), ', '.join(n.get('tags', []))), open=True, tags=(f'level{(depth-1) % len(colors)}',))
                insert(n.get('children', []), iid, depth+1)
        insert(self.roots)
        count = len(self.lookup)
        self.count_label.config(text=f'{count} zichtbaar')
        iid = str(id(self.selected)) if self.selected else ''
        if iid in self.lookup:
            self.tree.selection_set(iid)
            self.tree.see(iid)
        else:
            self.selected = None
            self.clear_form()
        self.title_window()

    def clear_form(self):
        self.updating = True
        for v in (self.title_var, self.tags_var, self.schedule_var, self.deadline_var): v.set('')
        self.status_var.set('TODO')
        self.notes.delete('1.0', 'end')
        self.notes.edit_modified(False)
        self.updating = False

    def show_selected(self):
        n = self.selected
        if n is None: return
        self.updating = True
        self.title_var.set(n['title'])
        self.status_var.set(n.get('status', 'TODO'))
        self.tags_var.set(', '.join(n.get('tags', [])))
        self.schedule_var.set(get_date(n, 'SCHEDULED'))
        self.deadline_var.set(get_date(n, 'DEADLINE'))
        self.notes.delete('1.0', 'end')
        self.notes.insert('1.0', '\n'.join(n.get('body', [])))
        self.notes.edit_modified(False)
        self.updating = False

    def on_select(self, event=None):
        ids = self.tree.selection()
        if not ids: return
        new = self.lookup.get(ids[0])
        if new is self.selected: return
        if self.selected and not self.apply(refresh=False):
            old = str(id(self.selected))
            if old in self.lookup: self.tree.selection_set(old)
            return
        self.selected = new
        self.show_selected()
    def apply(self, refresh=True):
        n = self.selected
        if not n: return True
        title = self.title_var.get().strip()
        if not title:
            messagebox.showerror('Ongeldige titel', 'De titel mag niet leeg zijn.')
            return False
        try:
            for value in (self.schedule_var.get().strip(), self.deadline_var.get().strip()):
                if value: dt.date.fromisoformat(value)
            tags = [x.strip().strip(':') for x in self.tags_var.get().split(',') if x.strip()]
            if any(not re.fullmatch(r'[\w@#%+\-]+', x) for x in tags): raise ValueError('Ongeldige tag.')
        except ValueError as ex:
            messagebox.showerror('Ongeldige invoer', str(ex))
            return False
        before = json.dumps(n, ensure_ascii=False)
        n['title'] = title
        n['status'] = self.status_var.get()
        n['org_keyword'] = n['status']
        n['tags'] = list(dict.fromkeys(tags))
        n['body'] = self.notes.get('1.0', 'end-1c').split('\n') if self.notes.get('1.0', 'end-1c') else []
        set_date(n, 'SCHEDULED', self.schedule_var.get().strip())
        set_date(n, 'DEADLINE', self.deadline_var.get().strip())
        if json.dumps(n, ensure_ascii=False) != before: self.mark()
        if refresh: self.refresh(n)
        return True

    def add(self, child=False):
        if not self.apply(refresh=False): return
        n = node()
        e = self.locate(self.selected) if self.selected else None
        if child and e: e[0]['children'].append(n)
        elif e: e[1].insert(e[2] + 1, n)
        else: self.roots.append(n)
        self.mark()
        self.refresh(n)
        self.show_selected()
        self.title_entry.focus_set()
        self.title_entry.select_range(0, 'end')

    def quick_status(self, status):
        if not self.selected or not self.apply(refresh=False):
            return
        if self.selected.get('status') != status:
            self.selected['status'] = status
            self.selected['org_keyword'] = status
            self.mark()
        self.status_var.set(status)
        self.refresh(self.selected)
        self.show_selected()

    def delete(self):
        e = self.locate(self.selected) if self.selected else None
        if not e: return
        count = sum(1 for _ in walk([e[0]]))
        if not messagebox.askyesno('Verwijderen', f'"{e[0]["title"]}" en {count-1} onderliggende taken verwijderen?'): return
        e[1].pop(e[2])
        self.selected = None
        self.mark()
        self.refresh()

    def indent(self):
        if not self.apply(refresh=False): return
        e = self.locate(self.selected) if self.selected else None
        if not e or e[2] == 0: return
        prev = e[1][e[2]-1]
        e[1].pop(e[2])
        prev['children'].append(e[0])
        self.mark(); self.refresh(self.selected)

    def outdent(self):
        if not self.apply(refresh=False): return
        e = self.locate(self.selected) if self.selected else None
        if not e or e[3] is None: return
        pe = self.locate(e[3])
        e[1].pop(e[2])
        pe[1].insert(pe[2]+1, e[0])
        self.mark(); self.refresh(self.selected)

    def move(self, direction):
        if not self.apply(refresh=False): return
        e = self.locate(self.selected) if self.selected else None
        if not e: return
        j = e[2]+direction
        if 0 <= j < len(e[1]):
            e[1][e[2]], e[1][j] = e[1][j], e[1][e[2]]
            self.mark(); self.refresh(self.selected)

    def tab_indent(self, event):
        self.indent()
        return 'break'

    def tab_outdent(self, event):
        self.outdent()
        return 'break'

    def confirm_discard(self):
        if not self.apply(refresh=False): return False
        if not self.dirty: return True
        answer = messagebox.askyesnocancel('Niet-opgeslagen wijzigingen', 'Wijzigingen opslaan voordat je verdergaat?')
        if answer is None: return False
        return self.save() if answer else True

    def new_file(self):
        if not self.confirm_discard(): return
        self.path = None
        self.roots, self.preamble, self.selected = [], [], None
        self.dirty = False
        self.clear_form(); self.refresh()

    def open_file(self):
        if not self.confirm_discard(): return
        name = filedialog.askopenfilename(filetypes=[('Org-mode, ORG.TXT en JSON', '*.org *.org.txt *.json'), ('Org-mode tekst', '*.org.txt'), ('Alle bestanden', '*.*')])
        if not name: return
        try:
            path = Path(name)
            text = path.read_text(encoding='utf-8-sig')
            if path.name.lower().endswith(('.org', '.org.txt')): roots, preamble = parse_org(text)
            elif path.suffix.lower() == '.json': roots, preamble = json.loads(text), []
            else: raise ValueError('Gebruik een .org-, .org.txt- of .json-bestand.')
            if not isinstance(roots, list): raise ValueError('Ongeldige bestandsstructuur.')
        except (OSError, ValueError, json.JSONDecodeError) as ex:
            messagebox.showerror('Openen mislukt', str(ex)); return
        self.path, self.roots, self.preamble = path, roots, preamble
        self.selected = None; self.dirty = False
        self.clear_form(); self.refresh()
        self.info.config(text=f'Geopend: {path}')

    def save_as(self):
        if not self.apply(refresh=False): return False
        name = filedialog.asksaveasfilename(defaultextension='.org', filetypes=[('Org-mode', '*.org'), ('Org-mode tekst', '*.org.txt'), ('JSON', '*.json')])
        if not name: return False
        self.path = Path(name)
        return self.save()

    def save(self):
        if not self.apply(refresh=False): return False
        if not self.path: return self.save_as()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.name.lower().endswith(('.org', '.org.txt')):
                text = '\n'.join(self.preamble + export_org(self.roots)) + '\n'
            elif self.path.suffix.lower() == '.json':
                text = json.dumps(self.roots, indent=2, ensure_ascii=False) + '\n'
            else: raise ValueError('Alleen .org, .org.txt en .json worden ondersteund.')
            temp = self.path.with_name(self.path.name + '.tmp')
            temp.write_text(text, encoding='utf-8')
            temp.replace(self.path)
        except (OSError, ValueError) as ex:
            messagebox.showerror('Opslaan mislukt', str(ex)); return False
        self.dirty = False
        self.title_window()
        self.info.config(text=f'Opgeslagen: {self.path}')
        return True

    def close(self):
        if self.confirm_discard(): self.destroy()

if __name__ == '__main__':
    OrgLite().mainloop()
