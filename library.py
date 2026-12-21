import json
import os
import re
import time
import zlib
from pathlib import Path

from PySide6.QtCore import Qt, QSize, QTimer, Signal, QObject, QThreadPool, QRunnable, QRectF, QRect, QPoint
from PySide6.QtGui import QColor, QPixmap, QPainter, QPainterPath, QLinearGradient, QPen, QFontMetrics
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QLineEdit, QMenu, QListView,
                              QListWidget, QListWidgetItem, QStyledItemDelegate, QStyle, QMessageBox)
from appearance import icon, label, row, button, font, shortcut, menu_at, INK, MUTED, ACCENT, PAPER
from books import FORMATS, clean_title, thumbnail, by_number
from views import DEFAULTS

HOME = Path(os.environ.get('ROOM305_HOME', Path(os.getenv('LOCALAPPDATA', Path.home()))/'Room305'))
COVERS = HOME / 'covers'
DB = HOME / 'bookshelf.json'
ORIGINAL = Path('E:/software/SumatraPDF/SumatraPDF-settings.txt')


class Library(QObject):
    error = Signal(str)

    def __init__(self):
        super().__init__()
        COVERS.mkdir(exist_ok=True, parents=True)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.save)
        self.data = {'books':{},'prefs':DEFAULTS.copy()}
        if DB.exists():
            try:
                self.data = json.loads(DB.read_text('utf-8'))
                old=self.data['prefs']
                if 'gap' not in old and old.get('px')==21 and old.get('line')==165 and old.get('family')=='Noto Serif SC':
                    old.update(px=DEFAULTS['px'],line=DEFAULTS['line'])
                self.data['prefs'] = {**DEFAULTS, **self.data['prefs']}
            except (ValueError,KeyError,TypeError):
                DB.rename(HOME/f'bookshelf-bad-{int(time.time())}.json')
        self.books, self.prefs = self.data['books'], self.data['prefs']
        if not DB.exists():
            self.import_recent()
            self.save()

    def import_recent(self):
        if not ORIGINAL.is_file():
            return 0
        paths = re.findall(r'FilePath = (.+)', ORIGINAL.read_text('utf-8-sig', errors='replace'))
        paths = [p for p in dict.fromkeys(paths) if Path(p).suffix.lower() in FORMATS and Path(p).is_file()]
        return self.add(paths[::-1])

    def add(self, paths):
        n = 0
        now = time.time()
        for i,p in enumerate(paths):
            p = os.path.abspath(p)
            if p in self.books:
                continue
            ext = '图集' if Path(p).is_dir() else Path(p).suffix[1:].upper()
            self.books[p] = dict(title=clean_title(p), ext=ext, added=now+i/10000)
            n += 1
        self.defer()
        return n

    def defer(self):
        self.timer.start(350)

    def save(self):
        self.timer.stop()
        tmp = DB.with_suffix(f'.{os.getpid()}.tmp')
        try:
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1),'utf-8')
            os.replace(tmp, DB)
        except OSError as e:
            self.error.emit(f'书架保存失败\n{e}')


class CoverEvents(QObject):
    done = Signal(str, str)


class CoverJob(QRunnable):
    def __init__(self, path, out, events):
        super().__init__()
        self.path,self.out,self.events = path,out,events

    def run(self):
        ok = False
        try:
            im = thumbnail(self.path)
            if im is not None:
                im.save(self.out, 'JPEG',quality=91)
                ok = True
        except Exception:
            pass
        self.events.done.emit(self.path, str(self.out) if ok else '')


PAIRS = [('#20594d','#bcdcc2'),('#9a4d3b','#ffdab1'),('#2e4865','#b1d1e4'),
         ('#755377','#ddc4df'),('#725131','#f2d5a0'),('#475d47','#d3dfa7')]


class BookTile(QStyledItemDelegate):
    def __init__(self, shelf):
        super().__init__(shelf)
        self.shelf = shelf

    def paint(self,p,opt,index):
        path = index.data(Qt.UserRole)
        rec = self.shelf.lib.books.get(path)
        if not rec:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = opt.rect.adjusted(4,3,-4,-3)
        p.setClipRect(r)
        if opt.state & (QStyle.State_MouseOver | QStyle.State_Selected):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor('#e8eeea'))
            p.drawRoundedRect(r,8,8)
        small = self.shelf.compact
        if small:
            c = QRect(r.x()+12,r.y()+6,42,60)
        else:
            w = min(134,r.width()-26)
            c = QRect(r.center().x()-w//2,r.y()+10,w,round(w*1.435))
        p.setPen(Qt.NoPen)
        for i,alpha in [(4,7),(2,14),(1,22)]:
            p.setBrush(QColor(27,41,37,alpha))
            p.drawRoundedRect(c.adjusted(-i//2,1,i//2,i+1),4,4)
        p.save()
        mask=QPainterPath()
        mask.addRoundedRect(QRectF(c),3,3)
        p.setClipPath(mask)
        pix = self.shelf.cover(path,rec)
        if pix and not pix.isNull():
            p.fillRect(c,QColor('#fff'))
            p.drawPixmap(c,pix)
        else:
            a,b=PAIRS[zlib.crc32(rec['title'].encode())%len(PAIRS)]
            p.fillRect(c,QColor(a))
            p.setPen(QPen(QColor(b),1))
            p.drawLine(c.x()+10,c.y()+20,c.right()-10,c.y()+20)
            if not small:
                p.setFont(font(18,600,'Noto Serif SC'))
                p.drawText(c.adjusted(12,32,-12,-28), Qt.AlignHCenter | Qt.TextWrapAnywhere,rec['title'][:18])
                p.setFont(font(11))
                p.drawText(c.adjusted(0,0,0,-14),Qt.AlignBottom|Qt.AlignHCenter,rec['ext'])
            else:
                p.setFont(font(10))
                p.drawText(c,Qt.AlignCenter,rec['ext'])
        gradient = QLinearGradient(c.x(),0,c.right(),0)
        for at,color in [(0,'#46000000'),(0.025,'#09ffffff'),(0.044,'#35000000'),(0.066,'#00ffffff'),(1,'#00ffffff')]:
            gradient.setColorAt(at,QColor(color))
        p.fillRect(c,gradient)
        if rec.get('fav'):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor('#f8b74a'))
            p.drawRoundedRect(c.right()-23,c.y()-4,18,27,4,4)
            icon('star','#553710').paint(p,QRect(c.right()-21,c.y()+4,14,14))
        p.restore()
        x = c.right()+15 if small else c.x()
        y = c.top()+5 if small else c.bottom()+9
        width = r.right()-x-16 if small else c.width()
        title = rec['title']
        f=font(15 if small else 14,600)
        p.setFont(f)
        p.setPen(QColor(INK))
        p.drawText(QRect(x,y,width,21),Qt.AlignVCenter,QFontMetrics(f).elidedText(title,Qt.ElideRight,width))
        p.setFont(font(12))
        p.setPen(QColor(MUTED))
        p.drawText(QRect(x,y+24,width,18),Qt.AlignVCenter,rec['ext'])
        percent=rec.get('progress',0)
        p.setPen(QColor(ACCENT if rec.get('opened') else '#84908b'))
        status = ('已读完' if percent>=1 else f'{min(99,int(percent*100))}%') if rec.get('opened') else '未读'
        p.drawText(QRect(x,y+24,width,18),Qt.AlignVCenter|Qt.AlignRight,status)
        if rec.get('opened'):
            p.fillRect(x,y+48,width,3,QColor('#dbe4df'))
            p.fillRect(x,y+48,max(2,round(width*percent)),3,QColor('#438473'))
        p.restore()


class Shelf(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.lib = win,win.lib
        self.compact = self.lib.data.get('compact',False)
        self.where = 0
        self.cache = {}
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.events = CoverEvents(self)
        self.events.done.connect(self.cover_ready)
        root = QVBoxLayout(self)
        root.setContentsMargins(0,0,0,0)
        root.setSpacing(0)
        self.top,t = row(70,(30,0,24,0),10,True)
        root.addWidget(self.top)
        logo=label()
        logo.setPixmap(icon('logo').pixmap(34,34))
        t.addWidget(logo)
        self.name=label('305 阅读室',19,True)
        t.addWidget(self.name)
        t.addStretch(1)
        self.search=QLineEdit()
        self.search.setObjectName('librarySearch')
        self.search.setPlaceholderText('搜索书架')
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(36)
        self.search.addAction(icon('search',MUTED),QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self.refresh)
        t.addWidget(self.search)
        self.addbtn=button(' 添加图书','plus','添加文件  Ctrl+O',win.pick,'primary',36)
        t.addWidget(self.addbtn)
        self.more=button('','more','添加文件夹、导入记录与帮助',self.more_menu)
        t.addWidget(self.more)
        self.controls,h=row(78,(32,4,24,0),4)
        root.addWidget(self.controls)
        self.heading=label('我的书架',22,True)
        h.addWidget(self.heading)
        self.counter = label('',13,False,MUTED)
        h.addSpacing(5)
        h.addWidget(self.counter)
        h.addStretch()
        self.filters = []
        for i,title in enumerate(('全部','在读','收藏')):
            btn=button(title,fn=lambda i=i:self.filter(i),style='chip',height=29)
            self.filters.append(btn)
            btn.setCheckable(True)
            h.addWidget(btn)
        self.filters[0].setChecked(True)
        h.addSpacing(5)
        self.sort=button('最近阅读','sort','排序方式',self.sort_menu)
        h.addWidget(self.sort)
        self.style_btn=button('','grid','切换书架布局',self.toggle)
        h.addWidget(self.style_btn)
        self.grid=QListWidget()
        self.grid.setItemDelegate(BookTile(self))
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setMovement(QListView.Static)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setUniformItemSizes(True)
        self.grid.setMouseTracking(True)
        self.grid.setCursor(Qt.PointingHandCursor)
        self.grid.setStyleSheet('QListWidget {background:transparent; border:0; padding:0;} QListWidget::item {padding:0;}')
        self.grid.setWordWrap(False)
        self.grid.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.grid.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.grid.itemClicked.connect(self.open_item)
        self.grid.itemActivated.connect(self.activate)
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self.context)
        self.body,h = row(None,(18,0,12,15))
        h.addWidget(self.grid)
        root.addWidget(self.body,1)
        self.empty=label('将图书拖到这里，或点击「添加图书」',16,False,MUTED)
        self.empty.setAlignment(Qt.AlignCenter)
        h.addWidget(self.empty)
        shortcut(self,'Ctrl+F',self.search.setFocus)
        shortcut(self,'Escape',self.search.clear)
        self.refresh()

    def cover(self,path,rec):
        if path not in self.cache:
            self.cache[path] = None
            if rec['ext'] not in ['TXT','MD']:
                try:
                    mtime = os.stat(path).st_mtime_ns
                except OSError:
                    return
                stamp = zlib.crc32(path.encode('utf-8'))
                out = COVERS/f'{stamp}-{mtime}.jpg'
                if out.exists():
                    self.cache[path]=QPixmap(str(out))
                else:
                    self.pool.start(CoverJob(path,out,self.events))
        return self.cache[path]

    def cover_ready(self,path,out):
        if out:
            self.cache[path]=QPixmap(out)
            self.grid.viewport().update()

    def open_item(self,item):
        self.win.open(item.data(Qt.UserRole))

    def activate(self,item):
        if self.isVisible():
            self.open_item(item)

    def toggle(self):
        self.compact = not self.compact
        self.lib.data['compact']=self.compact
        self.lib.defer()
        self.arrange()

    def resizeEvent(self,e):
        self.arrange()
        QTimer.singleShot(0,self.arrange)

    def arrange(self):
        w = self.width()
        narrow = w<650
        self.name.setVisible(w>=460)
        self.heading.setVisible(w>=610)
        self.top.layout().setContentsMargins(*( (12,0,8,0) if narrow else (30,0,24,0) ))
        self.controls.layout().setContentsMargins(*( (12,0,8,0) if narrow else (32,4,24,0) ))
        self.body.layout().setContentsMargins(*( (5,0,4,10) if narrow else (18,0,12,15) ))
        self.search.setFixedWidth(max(86,min(270,int(w*0.28))))
        self.top.setFixedHeight(56 if narrow else 70)
        self.controls.setFixedHeight(54 if narrow else 78)
        self.sort.setText('' if w<740 else ['最近阅读','添加时间','书名排序'][self.lib.data.get('sort',0)])
        self.sort.setFixedWidth(33 if w<740 else 105)
        self.style_btn.setIcon(icon('grid' if self.compact else 'list'))
        size = max(260,self.grid.viewport().width()-1)
        n = 1 if self.compact else max(2, size//(145 if narrow else 169))
        tile = size//n
        height = 78 if self.compact else int(min(134,tile-34)*1.435)+79
        dim = QSize(tile,height)
        if self.grid.gridSize()!=dim:
            self.grid.setGridSize(dim)
            self.grid.setIconSize(dim)
            for i in range(self.grid.count()):
                self.grid.item(i).setSizeHint(dim)
            self.grid.doItemsLayout()

    def filter(self,idx):
        self.where=idx
        for i,b in enumerate(self.filters):
            b.setChecked(i==idx)
        self.refresh()

    def refresh(self):
        text = self.search.text().strip().casefold()
        data = self.lib.books
        paths = [p for p,b in data.items() if (not text or text in (p+' '+b['title']).casefold())
                 and (self.where==0 or self.where==1 and b.get('opened') and b.get('progress',0)<1
                      or self.where==2 and b.get('fav'))]
        key=self.lib.data.get('sort',0)
        if key==2:
            paths.sort(key=lambda p:by_number(data[p]['title']))
        else:
            paths.sort(key=lambda p:(data[p].get('opened',0) if not key else 0,data[p]['added']),reverse=True)
        self.counter.setText(f'{len(paths)} 本')
        self.grid.setVisible(bool(paths))
        self.empty.setVisible(not paths)
        self.empty.setText('将图书拖到这里，或点击「添加图书」' if not data else '没有符合条件的图书')
        self.grid.clear()
        for p in paths:
            item=QListWidgetItem()
            item.setData(Qt.UserRole,p)
            item.setToolTip(data[p]['title']+'\n'+p)
            item.setSizeHint(self.grid.gridSize())
            self.grid.addItem(item)
        self.grid.scrollToTop()
        QTimer.singleShot(0,self.arrange)

    def sort_menu(self):
        menu=QMenu(self)
        for i,s in enumerate(['最近阅读','添加时间','书名排序']):
            a=menu.addAction(s)
            a.setCheckable(True)
            a.setChecked(self.lib.data.get('sort',0)==i)
            a.triggered.connect(lambda checked=False,i=i:self.set_sort(i))
        menu_at(menu,self.sort)

    def set_sort(self,i):
        self.lib.data['sort']=i
        self.lib.defer()
        self.refresh()

    def more_menu(self):
        m=QMenu(self)
        m.addAction('添加图书文件夹…',self.win.folder)
        m.addAction('打开漫画图片文件夹…',self.win.comic_folder)
        m.addAction('导入 SumatraPDF 最近图书',self.import_sumatra)
        m.addSeparator()
        m.addAction('阅读操作与快捷键',self.win.help)
        menu_at(m,self.more)

    def import_sumatra(self):
        n=self.lib.import_recent()
        self.filter(0)
        QMessageBox.information(self,'导入完成',f'新加入 {n} 本图书。仅导入仍存在的文件，阅读位置独立记录。')

    def context(self,pos):
        item=self.grid.itemAt(pos)
        if not item:
            return
        path=item.data(Qt.UserRole)
        rec=self.lib.books[path]
        m=QMenu(self)
        m.addAction('继续阅读',lambda:self.win.open(path))
        def favorite():
            rec['fav']=not rec.get('fav',False)
            self.lib.defer()
            self.refresh()
        m.addAction('取消收藏' if rec.get('fav') else '收藏',favorite)
        m.addAction('打开所在文件夹',lambda:os.startfile(str(Path(path).parent)))
        m.addSeparator()
        m.addAction('从书架移除…',lambda:self.win.remove(path))
        m.exec(self.grid.viewport().mapToGlobal(pos))
