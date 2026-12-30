#!/usr/bin/env python3
"""OrgLite GUI - standard-library Tkinter Org-mode task manager."""
import datetime as dt
import json
import os
import re
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path

ICON_PNG_BASE64 = 'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAAAXNSR0IArs4c6QAAAARnQU1BAACxjwv8YQUAAAAJcEhZcwAACxMAAAsTAQCanBgAAACNSURBVDhPzdJBCsIwEEbhD2/Q3qK30tuoIOJ1PILoXdq1i7pJJY6xUVzog0B4mfxDyPBPrNBjrKwey3hZOuiiLNCl2ifGKGa41y4e/SwtdlG+G9DgiGs8yHn1hAZnbDNXrJ3kHuu0b3EJl9UCpo6HQueJ2QAp5IRN5nKqATWK3zh8MEhDlNJ4fjXKv+EGN54wBkxVtSkAAAAASUVORK5CYII='
STATES = ('TODO', 'NEXT', 'WAIT', 'DONE', 'OVERDUE', 'CANCELLED')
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
            line = body[i]
            prefix, tail = line[:m.start(2)], line[m.end(2):]
            weekday = dt.date.fromisoformat(value).strftime('%a')
            tail = re.sub(r'^\s+(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)(?=[\s>\]])', ' ' + weekday, tail, count=1, flags=re.I)
            if re.match(r'^[>\]]', tail): tail = ' ' + weekday + tail
            body[i] = prefix + value + tail
        else:
            for i in reversed(indices): body.pop(i)
    elif value:
        body.insert(0, f'{kind}: <{value} {dt.date.fromisoformat(value).strftime("%a")}>')

def org_preamble(lines, date=None):
    date = date or dt.date.today()
    header = ['#+TITLE: TO-DO_list', f'#+DATE: {date.isoformat()}',
              '#+TODO: TODO NEXT WAIT | DONE OVERDUE CANCELLED', '#+STARTUP: overview']
    managed = re.compile(r'^#\+(TITLE|DATE|TODO|STARTUP):', re.I)
    return header + [line for line in lines if not managed.match(line.strip())]

def validate_nodes(roots):
    if not isinstance(roots, list): raise ValueError('JSON: hoofdstructuur moet een lijst zijn.')
    count = 0
    def check(items, depth=1):
        nonlocal count
        if depth > 100: raise ValueError('JSON: taakhiërarchie te diep.')
        for n in items:
            count += 1
            if count > 100000: raise ValueError('JSON: te veel taken.')
            if not isinstance(n, dict) or not isinstance(n.get('title'), str) or not n['title'].strip(): raise ValueError('JSON: ongeldige taak of titel.')
            if n.get('status', 'TODO') not in STATES: raise ValueError('JSON: onbekende status.')
            for key in ('tags', 'body'):
                if not isinstance(n.get(key, []), list) or not all(isinstance(x, str) for x in n.get(key, [])): raise ValueError('JSON: ongeldige ' + key)
            if not isinstance(n.get('children', []), list): raise ValueError('JSON: children moet een lijst zijn.')
            n.setdefault('status', 'TODO'); n.setdefault('tags', []); n.setdefault('body', []); n.setdefault('children', [])
            n.setdefault('priority', ''); n.setdefault('org_keyword', n['status'])
            check(n['children'], depth+1)
    check(roots)
    return roots

PDF_LEVEL_COLORS = ('#925400', '#167347', '#145DA0', '#7945A8', '#286F78', '#9B3F58')

def pdf_rows(roots):
    """Return every task, including children of collapsed/filtered headings."""
    def visit(items, depth=1):
        for n in items:
            yield n, depth
            yield from visit(n.get('children', []), depth + 1)
    return list(visit(roots))

def _pdf_font():
    """Locate a locally installed TrueType font. No pip dependency."""
    import os
    choices = []
    windir = os.environ.get('WINDIR', r'C:\Windows')
    for name in ('segoeui.ttf', 'arial.ttf', 'calibri.ttf'):
        choices.append(Path(windir) / 'Fonts' / name)
    choices += [Path('/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf'),
                Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
                Path('/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf')]
    for path in choices:
        if path.is_file(): return path
    raise OSError('Geen TrueType-lettertype gevonden. Controleer de Windows-map Fonts.')

class _TrueType:
    """Minimal read-only TTF parser for Unicode PDF embedding."""
    def __init__(self, path):
        import struct
        self.data = Path(path).read_bytes()
        self.name = 'OrgModeLiteUnicode'
        u16 = lambda p: struct.unpack_from('>H', self.data, p)[0]
        u32 = lambda p: struct.unpack_from('>I', self.data, p)[0]
        count = u16(4)
        tables = {}
        for i in range(count):
            tag, checksum, offset, length = struct.unpack_from('>4sIII', self.data, 12 + i*16)
            tables[tag.decode('ascii')] = (offset, length)
        self.tables = tables
        for required in ('head', 'hhea', 'hmtx', 'maxp', 'cmap'):
            if required not in tables: raise ValueError('Het geselecteerde TTF-lettertype is ongeschikt.')
        head = tables['head'][0]
        self.units = u16(head + 18)
        self.bbox = struct.unpack_from('>hhhh', self.data, head + 36)
        hhea = tables['hhea'][0]
        self.ascent, self.descent = struct.unpack_from('>hh', self.data, hhea + 4)
        self.metrics_count = u16(hhea + 34)
        self.num_glyphs = u16(tables['maxp'][0] + 4)
        hmtx = tables['hmtx'][0]
        self.advances = [u16(hmtx + 4*i) for i in range(self.metrics_count)]
        cmap = tables['cmap'][0]
        cmap_count = u16(cmap + 2)
        candidates = []
        for i in range(cmap_count):
            platform, encoding, suboff = struct.unpack_from('>HHI', self.data, cmap+4+i*8)
            offset = cmap + suboff
            fmt = u16(offset)
            if fmt in (4, 12) and (platform == 3 or platform == 0):
                candidates.append((fmt, offset))
        if not candidates: raise ValueError('Het lettertype heeft geen Unicode-cmap.')
        self.cmap_format, self.cmap_offset = sorted(candidates, reverse=True)[0]
        if self.cmap_format == 12:
            groups = u32(self.cmap_offset + 12)
            self.groups = [struct.unpack_from('>III', self.data, self.cmap_offset+16+12*i) for i in range(groups)]
        else:
            base = self.cmap_offset
            segs = u16(base+6)//2
            endpos = base+14
            startpos = endpos+2*segs+2
            deltas = startpos+2*segs
            ranges = deltas+2*segs
            self.segments = [(u16(startpos+2*i), u16(endpos+2*i), u16(deltas+2*i), u16(ranges+2*i), ranges+2*i) for i in range(segs)]

    def glyph(self, cp):
        import struct
        if self.cmap_format == 12:
            lo, hi = 0, len(self.groups)
            while lo < hi:
                mid = (lo+hi)//2
                start, end, glyph = self.groups[mid]
                if cp < start: hi = mid
                elif cp > end: lo = mid+1
                else: return glyph + cp-start
            return 0
        if cp > 65535: return 0
        for start, end, delta, range_offset, range_pos in self.segments:
            if start <= cp <= end:
                if not range_offset: return (cp + delta) & 0xffff
                pos = range_pos + range_offset + 2*(cp-start)
                if pos+2 > len(self.data): return 0
                gid = struct.unpack_from('>H', self.data, pos)[0]
                return (gid + delta) & 0xffff if gid else 0
        return 0

    def advance(self, cp):
        glyph = self.glyph(cp)
        return self.advances[min(glyph, self.metrics_count-1)] * 1000 / self.units


def export_tasks_pdf(path, roots, title='OrgModeLite - takenlijst'):
    """Landscape A4, Unicode embedded TTF, color hierarchy, long-row pagination."""
    import struct
    import zlib
    font = _TrueType(_pdf_font())
    W, H = 842, 595
    xcols = (42, 455, 535, 628, 720)
    ends = (448, 528, 621, 713, 800)
    pages, cmds = [], []
    y = 0
    used_chars = set()
    def rgb(ink, stroke=False):
        values = tuple(int(ink[i:i+2], 16)/255 for i in (1,3,5))
        return ('%.3f %.3f %.3f ' % values) + ('RG' if stroke else 'rg')
    def cid_text(value):
        value = str(value)
        used_chars.update(value)
        return '<' + ''.join(f'{ord(ch):04X}' if ord(ch) <= 65535 else f'{ord(ch):04X}' for ch in value) + '>'
    # Map arbitrary Unicode characters to 16-bit CIDs, including emoji.
    cid_map = {}
    def encode(value):
        chars = []
        for ch in str(value):
            if ch not in cid_map:
                if len(cid_map) >= 65534: raise ValueError('Te veel verschillende tekens voor PDF-export.')
                cid_map[ch] = len(cid_map)+1
            chars.append(f'{cid_map[ch]:04X}')
        return '<' + ''.join(chars) + '>'
    def text(x, yy, value, size=9, ink='#222222'):
        cmds.append(f'{rgb(ink)} BT /F1 {size} Tf 1 0 0 1 {x:.2f} {yy:.2f} Tm {encode(value)} Tj ET')
    def line(x1, yy, x2, ink='#e5e9ed'):
        cmds.append(f'{rgb(ink,True)} 0.45 w {x1} {yy:.2f} m {x2} {yy:.2f} l S')
    def new_page():
        nonlocal cmds, y
        if cmds: pages.append(cmds)
        cmds = []
        text(42, 553, title, 15, '#23364b')
        text(42, 532, 'Exportdatum: '+dt.date.today().isoformat(), 9, '#666666')
        line(42, 519, 800, '#9ba9b8')
        for x, label in zip(xcols, ('Taak','Status','Planning','Deadline','Tags')):
            text(x, 500, label, 9, '#23364b')
        line(42, 491, 800, '#9ba9b8')
        y = 473
    def width(value, size=9):
        return sum(font.advance(ord(ch)) for ch in str(value)) * size/1000
    def wrap(value, maxwidth):
        # Exact glyph advances; long unbroken strings also wrap.
        result = []
        for paragraph in str(value).split('\n'):
            if not paragraph: result.append(''); continue
            linebuf = ''
            for word in re.findall(r'\S+\s*', paragraph):
                if linebuf and width(linebuf + word.rstrip()) > maxwidth:
                    result.append(linebuf.rstrip()); linebuf = ''
                for char in word:
                    if linebuf and width(linebuf + char) > maxwidth:
                        result.append(linebuf.rstrip()); linebuf = ''
                    linebuf += char
            result.append(linebuf.rstrip())
        return result or ['']
    new_page()
    rows = pdf_rows(roots)
    if not rows: text(42, y, 'Geen taken.', 10, '#666666')
    for n, depth in rows:
        ink = '#808080' if n.get('status') == 'DONE' else PDF_LEVEL_COLORS[(depth-1)%len(PDF_LEVEL_COLORS)]
        indent = min(depth-1,12)*12
        title_lines = wrap(n.get('title',''), ends[0]-xcols[0]-indent-6)
        tags_lines = wrap(', '.join(n.get('tags',[])), ends[4]-xcols[4]-5)
        total = max(len(title_lines),len(tags_lines))
        pos = 0
        while pos < total:
            # 12pt baseline spacing; never let the separator cross a text baseline.
            available = max(0, int((y-52)/12))
            if available < 1:
                new_page(); continue
            take = min(available, total-pos)
            for j in range(take):
                i = pos+j
                if i < len(title_lines): text(xcols[0]+indent, y-j*12, title_lines[i], 9, ink)
                if i < len(tags_lines): text(xcols[4], y-j*12, tags_lines[i], 9, ink)
            if pos == 0:
                text(xcols[1],y,n.get('status','TODO'),9,ink)
                text(xcols[2],y,get_date(n,'SCHEDULED'),9,ink)
                text(xcols[3],y,get_date(n,'DEADLINE'),9,ink)
            separator = y-(take-1)*12-12
            line(42,separator,800)
            y = separator-17
            pos += take
            if pos < total: new_page()
    pages.append(cmds)
    # PDF objects, Type0/CIDFontType2 and embedded TTF. All CIDs map to Unicode.
    objects=[None]
    def obj(data): objects.append(data);return len(objects)-1
    def stream(raw, compress=True):
        payload = zlib.compress(raw) if compress else raw
        flt = '/Filter /FlateDecode ' if compress else ''
        return obj(f'<< /Length {len(payload)} {flt}>>\nstream\n'.encode()+payload+b'\nendstream')
    catalog=obj(b''); tree=obj(b'')
    font_file=stream(font.data)
    scale=lambda x:round(x*1000/font.units)
    bbox=' '.join(str(scale(v)) for v in font.bbox)
    descriptor=obj(f'<< /Type /FontDescriptor /FontName /OrgModeLiteUnicode /Flags 32 /FontBBox [{bbox}] /ItalicAngle 0 /Ascent {scale(font.ascent)} /Descent {scale(font.descent)} /CapHeight {scale(font.ascent)} /StemV 80 /FontFile2 {font_file} 0 R >>'.encode())
    cidgid=bytearray(2*(len(cid_map)+1))
    widths=[]
    for char,cid in cid_map.items():
        cp=ord(char)
        gid=font.glyph(cp)
        if not gid: gid=font.glyph(0x25A1)  # visible missing-glyph square
        struct.pack_into('>H',cidgid,2*cid,gid)
        widths.append(f'{cid} [{round(font.advance(cp))}]')
    map_id=stream(bytes(cidgid))
    cidfont=obj(('<< /Type /Font /Subtype /CIDFontType2 /BaseFont /OrgModeLiteUnicode /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> '+f'/FontDescriptor {descriptor} 0 R /DW 1000 /W [ '+ ' '.join(widths) + f' ] /CIDToGIDMap {map_id} 0 R >>').encode())
    bf=[]
    for ch,cid in cid_map.items():
        bf.append(f'<{cid:04X}> <{ch.encode("utf-16-be").hex().upper()}>')
    cmap_lines=['/CIDInit /ProcSet findresource begin','12 dict begin','begincmap','/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def','/CMapName /OrgModeLiteMap def','/CMapType 2 def','1 begincodespacerange','<0000> <FFFF>','endcodespacerange']
    for start in range(0,len(bf),100):
        chunk=bf[start:start+100]
        cmap_lines += [f'{len(chunk)} beginbfchar']+chunk+['endbfchar']
    cmap_lines += ['endcmap','CMapName currentdict /CMap defineresource pop','end','end']
    unicode_id=stream(('\n'.join(cmap_lines)+'\n').encode())
    type0=obj(f'<< /Type /Font /Subtype /Type0 /BaseFont /OrgModeLiteUnicode /Encoding /Identity-H /DescendantFonts [{cidfont} 0 R] /ToUnicode {unicode_id} 0 R >>'.encode())
    page_ids=[]
    for commands in pages:
        stream_id=stream(('\n'.join(commands)+'\n').encode('ascii'))
        page_ids.append(obj(f'<< /Type /Page /Parent {tree} 0 R /MediaBox [0 0 {W} {H}] /Resources << /Font << /F1 {type0} 0 R >> >> /Contents {stream_id} 0 R >>'.encode()))
    objects[tree]=('<< /Type /Pages /Kids ['+' '.join(f'{i} 0 R' for i in page_ids)+f'] /Count {len(page_ids)} >>').encode()
    objects[catalog]=f'<< /Type /Catalog /Pages {tree} 0 R >>'.encode()
    output=bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n');offsets=[0]
    for i,data in enumerate(objects[1:],1):
        offsets.append(len(output));output.extend(f'{i} 0 obj\n'.encode()+data+b'\nendobj\n')
    xref=len(output)
    output.extend(f'xref\n0 {len(objects)}\n0000000000 65535 f \n'.encode())
    for offset in offsets[1:]:output.extend(f'{offset:010d} 00000 n \n'.encode())
    output.extend(f'trailer\n<< /Size {len(objects)} /Root {catalog} 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    Path(path).write_bytes(output)
    return len(pages)


def reparent_task(roots, moving, target):
    """Move a whole subtree under target; reject cycles and self-parenting."""
    if moving is target:
        raise ValueError('Een taak kan geen subtaak van zichzelf zijn.')
    if any(n is target for n, *_ in walk([moving])):
        raise ValueError('Een taak kan niet onder een eigen subtaak worden geplaatst.')
    entry = next((e for e in walk(roots) if e[0] is moving), None)
    if entry is None or not any(n is target for n, *_ in walk(roots)):
        raise ValueError('De taak of de bestemming bestaat niet meer.')
    entry[1].pop(entry[2])
    target.setdefault('children', []).append(moving)

def walk(nodes, parent=None):
    for i, n in enumerate(nodes):
        yield n, nodes, i, parent
        yield from walk(n.get('children', []), n)

class OrgLite(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('OrgModeLite')
        # Embedded PNG keeps the program standalone (no separate image needed).
        self.app_icon = tk.PhotoImage(data=ICON_PNG_BASE64)
        self.iconphoto(True, self.app_icon)
        self.geometry('1100x640')
        self.minsize(750, 480)
        self.path = None
        self.roots, self.preamble = [], []
        self.selected = None
        self.dirty = False
        self.updating = False
        self.filter_var = tk.StringVar(value='ALL')
        self.previous_filter = 'ALL'
        self.expanded_nodes = set()
        self.expansion_initialized = False
        self.tree_rebuilding = False
        self._confirming_title = False
        self._drag_source = None
        self._drag_start = None
        self._drag_active = False
        self.title_var = tk.StringVar()
        self.status_var = tk.StringVar(value='TODO')
        self.tags_var = tk.StringVar()
        self.schedule_var = tk.StringVar()
        self.deadline_var = tk.StringVar()
        appdata = os.environ.get('APPDATA')
        config_dir = (Path(appdata) if appdata else Path.home() / '.config') / 'OrgModeLite'
        self.recent_config = config_dir / 'recent.json'
        self.legacy_recent_config = Path.home() / '.orgmodelite_recent.json'
        self.recent_files = self.load_recent()
        self.build()
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.bind('<Control-s>', lambda e: self.save())
        self.bind('<Control-o>', lambda e: self.open_file())
        self.bind('<Control-n>', lambda e: self.add(False))
        self.bind('<F2>', lambda e: self.title_entry.focus_set())
        self.refresh()

    def load_recent(self):
        try:
            # One-time migration from the older home-directory location.
            source = self.recent_config if self.recent_config.exists() else self.legacy_recent_config
            items = json.loads(source.read_text(encoding='utf-8'))
            if source == self.legacy_recent_config and isinstance(items, list):
                try:
                    self.recent_config.parent.mkdir(parents=True, exist_ok=True)
                    self.recent_config.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding='utf-8')
                except OSError:
                    pass
            if isinstance(items, list):
                return [x for x in items if isinstance(x, str)][:10]
        except (OSError, ValueError):
            pass
        return []

    def remember_recent(self, path):
        value = str(Path(path).resolve())
        self.recent_files = [value] + [x for x in self.recent_files if x != value]
        self.recent_files = self.recent_files[:10]
        try:
            self.recent_config.parent.mkdir(parents=True, exist_ok=True)
            self.recent_config.write_text(json.dumps(self.recent_files, ensure_ascii=False, indent=2), encoding='utf-8')
        except OSError:
            pass  # Recent files are optional; never block saving.
        self.update_recent_menu()

    def update_recent_menu(self):
        self.recent_menu.delete(0, 'end')
        if not self.recent_files:
            self.recent_menu.add_command(label='(Geen recente bestanden)', state='disabled')
        for path in self.recent_files:
            self.recent_menu.add_command(label=path, command=lambda p=path: self.open_recent(p))

    def open_recent(self, path):
        self.open_path(path)

    def center_popup(self, popup):
        popup.update_idletasks()
        self.update_idletasks()
        width, height = popup.winfo_width(), popup.winfo_height()
        x = self.winfo_rootx() + (self.winfo_width() - width) // 2
        y = self.winfo_rooty() + (self.winfo_height() - height) // 2
        popup.geometry(f'+{max(0, x)}+{max(0, y)}')

    def about(self):
        popup = tk.Toplevel(self)
        popup.title('Over OrgModeLite')
        popup.resizable(False, False)
        popup.transient(self)
        popup.iconphoto(True, self.app_icon)
        content = ttk.Frame(popup, padding=20)
        content.pack(fill='both', expand=True)
        ttk.Label(content, image=self.app_icon).pack(pady=(0, 10))
        ttk.Label(content, text='OrgModeLite v22', font=('TkDefaultFont', 12, 'bold')).pack()
        ttk.Label(content, text='Een eenvoudige grafische taakbeheerder voor Org-mode.\n'
                  'Beheer taken, subtaken, statussen, notities en planning.\n'
                  'Ondersteunt .org, .org.txt en .json.\n\nGebouwd met Python en Tkinter.\n\n© Merlebecque (2027)',
                  justify='center').pack(pady=10)
        ttk.Button(content, text='Sluiten', command=popup.destroy).pack(pady=(5, 0))
        self.center_popup(popup)
        popup.grab_set()
        popup.focus_set()

    def build(self):
        menu = tk.Menu(self)
        fm = tk.Menu(menu, tearoff=False)
        for label, fn in [('Nieuw bestand', self.new_file), ('Openen...', self.open_file), ('Opslaan', self.save), ('Opslaan als...', self.save_as), ('Afsluiten', self.close)]:
            fm.add_command(label=label, command=fn)
        fm.insert_command(4, label='Exporteren naar PDF...', command=self.export_pdf)
        self.recent_menu = tk.Menu(fm, tearoff=False)
        fm.insert_cascade(2, label='Recent', menu=self.recent_menu)
        self.update_recent_menu()
        menu.add_cascade(label='Bestand', menu=fm)
        menu.add_command(label='Over', command=self.about)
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
        f = ttk.Combobox(filterbar, textvariable=self.filter_var, values=('ALL', 'TODO', 'NEXT', 'WAIT', 'DONE', 'OVERDUE', 'CANCELLED'), state='readonly', width=13)
        f.pack(side='left', padx=8)
        f.bind('<<ComboboxSelected>>', self.change_filter)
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
        self.tree.bind('<ButtonPress-1>', self.drag_start)
        self.tree.bind('<ButtonRelease-1>', self.drag_release)
        self.tree.bind('<B1-Motion>', self.drag_motion)
        self.tree.bind('<<TreeviewOpen>>', self.remember_expansion)
        self.tree.bind('<<TreeviewClose>>', self.remember_expansion)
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
            if label == 'Titel':
                self.title_entry = field
                self.title_entry.bind('<Return>', self.confirm_title_enter)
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
        self.title('OrgModeLite | ' + (str(self.path) if self.path else 'Nieuw bestand') + (' *' if self.dirty else ''))

    def locate(self, n):
        return next((e for e in walk(self.roots) if e[0] is n), None)

    def matches(self, n):
        f = self.filter_var.get()
        if f == 'ALL': return True
        if f == 'OVERDUE':
            d = get_date(n, 'DEADLINE')
            return n.get('status') == 'OVERDUE' or bool(d and d < dt.date.today().isoformat() and n.get('status') not in ('DONE', 'CANCELLED'))
        return n.get('status') == f or (f == 'NEXT' and n.get('org_keyword') == 'NEXT')

    def change_filter(self, event=None):
        if not self.apply(refresh=False):
            self.filter_var.set(self.previous_filter)
            return
        self.previous_filter = self.filter_var.get()
        self.refresh()

    def remember_expansion(self, event=None):
        if self.tree_rebuilding: return
        iid = self.tree.focus()
        if iid not in self.lookup: return
        n = self.lookup[iid]
        if self.tree.item(iid, 'open'): self.expanded_nodes.add(id(n))
        else: self.expanded_nodes.discard(id(n))

    def refresh(self, select=None):
        if select is not None: self.selected = select
        self.tree_rebuilding = True
        self.tree.delete(*self.tree.get_children())
        self.lookup = {}
        if not self.expansion_initialized:
            self.expanded_nodes = {id(n) for n, *_ in walk(self.roots)}
            self.expansion_initialized = True
        colors = ('#925400', '#167347', '#145DA0', '#7945A8', '#286F78', '#9B3F58')
        for index, color in enumerate(colors):
            self.tree.tag_configure(f'level{index}', foreground=color)
        self.tree.tag_configure('done', foreground='#808080')
        def insert(nodes, parent='', depth=1):
            for n in nodes:
                match = self.matches(n)
                descendants = self.filter_var.get() != 'ALL' and any(self.matches(x) for x, *_ in walk(n.get('children', [])))
                if not match and not descendants: continue
                iid = str(id(n))
                self.lookup[iid] = n
                self.tree.insert(parent, 'end', iid=iid, text=n['title'], values=(n.get('status', 'TODO'), get_date(n, 'SCHEDULED'), get_date(n, 'DEADLINE'), ', '.join(n.get('tags', []))), open=(id(n) in self.expanded_nodes), tags=(('done',) if n.get('status') == 'DONE' else (f'level{(depth-1) % len(colors)}',)))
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
        self.tree_rebuilding = False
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
        if self._drag_active: return
        if new is self.selected: return
        if self.selected and not self.apply(refresh=False):
            old = str(id(self.selected))
            if old in self.lookup: self.tree.selection_set(old)
            return
        self.selected = new
        self.show_selected()
    def confirm_title_enter(self, event=None):
        if self._confirming_title: return 'break'
        self._confirming_title = True
        try:
            if self.selected is not None and self.apply():
                self.tree.focus_set()
        finally:
            self._confirming_title = False
        return 'break'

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
        new_status = self.status_var.get()
        if new_status != n.get('status', 'TODO'): n['org_keyword'] = new_status
        n['status'] = new_status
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
        self.expanded_nodes.add(id(n))
        if child and e: self.expanded_nodes.add(id(e[0]))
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
        if not self.apply(refresh=False): return
        e = self.locate(self.selected) if self.selected else None
        if not e: return
        count = sum(1 for _ in walk([e[0]]))
        if not messagebox.askyesno('Verwijderen', f'"{e[0]["title"]}" en {count-1} onderliggende taken verwijderen?'): return
        e[1].pop(e[2])
        self.selected = None
        self.mark()
        self.refresh()

    def drag_start(self, event):
        # Do not start dragging on disclosure triangles, headers or empty space.
        self._drag_source = None
        self._drag_start = None
        self._drag_active = False
        iid = self.tree.identify_row(event.y)
        if not iid or self.tree.identify_region(event.x, event.y) not in ('tree', 'cell'):
            return
        if self.tree.identify_element(event.x, event.y) == 'Treeitem.indicator':
            return
        source = self.lookup.get(iid)
        if source is None: return
        # Persist the original detail pane before Treeview changes selection.
        if not self.apply(refresh=False): return 'break'
        self._drag_source = source
        self._drag_start = (event.x_root, event.y_root)

    def drag_motion(self, event):
        if self._drag_source is None or self._drag_start is None: return
        if abs(event.x_root-self._drag_start[0])+abs(event.y_root-self._drag_start[1]) >= 12:
            self._drag_active = True
            # Keep the original selection while dragging.
            iid = str(id(self._drag_source))
            if iid in self.lookup:
                self.tree.selection_set(iid)

    def drag_release(self, event):
        source = self._drag_source
        active = self._drag_active
        self._drag_source = None
        self._drag_start = None
        self._drag_active = False
        if not active or source is None: return
        target = self.lookup.get(self.tree.identify_row(event.y))
        if target is None or target is source:
            self.refresh(source)
            self.show_selected()
            return
        if any(n is target for n, *_ in walk([source])):
            messagebox.showwarning('Verplaatsen niet mogelijk',
                'Een taak kan niet onder een eigen subtaak worden geplaatst.')
            self.refresh(source)
            self.show_selected()
            return
        if not messagebox.askyesno('Subtaak maken',
                f'Wil je "{source["title"]}" als subtaak van "{target["title"]}" plaatsen?'):
            self.refresh(source)
            self.show_selected()
            return
        try:
            reparent_task(self.roots, source, target)
        except ValueError as ex:
            messagebox.showwarning('Verplaatsen niet mogelijk', str(ex))
            self.refresh(source)
            self.show_selected()
            return
        self.expanded_nodes.add(id(target))
        self.selected = source
        self.mark()
        self.refresh(source)
        self.show_selected()

    def indent(self):
        if not self.apply(refresh=False): return
        e = self.locate(self.selected) if self.selected else None
        if not e or e[2] == 0: return
        prev = e[1][e[2]-1]
        e[1].pop(e[2])
        prev['children'].append(e[0])
        self.expanded_nodes.add(id(prev))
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
        self.roots, self.preamble, self.selected = [], org_preamble([]), None
        self.expansion_initialized = False
        self.dirty = False
        self.clear_form(); self.refresh()

    def open_file(self):
        name = filedialog.askopenfilename(filetypes=[('Org-mode, ORG.TXT en JSON', '*.org *.org.txt *.json'), ('Org-mode tekst', '*.org.txt'), ('Alle bestanden', '*.*')])
        if name: self.open_path(name)

    def open_path(self, name):
        if not self.confirm_discard(): return
        try:
            path = Path(name)
            text = path.read_text(encoding='utf-8-sig')
            if path.name.lower().endswith(('.org', '.org.txt')): roots, preamble = parse_org(text)
            elif path.suffix.lower() == '.json': roots, preamble = json.loads(text), []
            else: raise ValueError('Gebruik een .org-, .org.txt- of .json-bestand.')
            validate_nodes(roots)
        except (OSError, ValueError) as ex:
            messagebox.showerror('Openen mislukt', str(ex)); return
        self.path, self.roots, self.preamble = path, roots, preamble
        self.selected = None; self.dirty = False
        self.expansion_initialized = False
        self.clear_form(); self.refresh()
        self.info.config(text=f'Geopend: {path}')
        self.remember_recent(path)

    def export_pdf(self):
        if not self.apply(refresh=False): return
        name = filedialog.asksaveasfilename(title='Takenlijst exporteren naar PDF',
                 defaultextension='.pdf', filetypes=[('PDF-bestand', '*.pdf')],
                 initialfile=(self.path.stem if self.path else 'takenlijst') + '.pdf')
        if not name: return
        try:
            count = export_tasks_pdf(name, self.roots, 'OrgModeLite - takenlijst')
        except (OSError, ValueError, UnicodeError) as ex:
            messagebox.showerror('PDF-export mislukt', str(ex))
            return
        self.info.config(text=f'PDF geëxporteerd ({count} pagina(s)): {name}')
        messagebox.showinfo('PDF-export', f'Takenlijst opgeslagen als PDF ({count} pagina(s)).')

    def save_as(self):
        if not self.apply(refresh=False): return False
        name = filedialog.asksaveasfilename(defaultextension='.org', filetypes=[('Org-mode', '*.org'), ('Org-mode tekst', '*.org.txt'), ('JSON', '*.json')])
        if not name: return False
        previous_path = self.path
        self.path = Path(name)
        if self.save():
            return True
        self.path = previous_path
        self.title_window()
        return False

    def save(self):
        if not self.apply(refresh=False): return False
        if not self.path: return self.save_as()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.name.lower().endswith(('.org', '.org.txt')):
                self.preamble = org_preamble(self.preamble)
                headings = export_org(self.roots)
                preamble = list(self.preamble)
                if headings:
                    while preamble and not preamble[-1].strip(): preamble.pop()
                    text = '\n'.join(preamble + [''] + headings) + '\n'
                else:
                    text = '\n'.join(preamble) + '\n'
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
        self.remember_recent(self.path)
        return True

    def close(self):
        if self.confirm_discard(): self.destroy()

if __name__ == '__main__':
    OrgLite().mainloop()
