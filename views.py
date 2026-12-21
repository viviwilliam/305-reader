"""Paginated text layout and a DPI-aware page canvas."""
from __future__ import annotations

import math
from PySide6.QtCore import Qt, QRectF, QPointF, QSizeF, QTimer, Signal, QEvent
from PySide6.QtGui import (QTextDocument, QTextCursor, QTextBlockFormat, QTextCharFormat,
                           QTextOption, QAbstractTextDocumentLayout, QPainter, QPalette,
                           QColor, QImage, QFont, QPen, QPainterPath, QImageReader, QLinearGradient)
from PySide6.QtWidgets import QWidget, QApplication, QMenu
from PIL import Image

from appearance import font
from books import PDF_LOCK, pdf_image, resize_page
from frames import line_depth

PAPERS = [('#ffffff', '#291a0a'), ('#f4ecd9', '#463b2a'), ('#e3efdf', '#293b30'), ('#202624', '#ced7d1')]
DEFAULTS = dict(family='Noto Serif SC', px=19, line=168, margin=7, paper=0, bold=False, enhance=True, strength=1,
                gap=12, color='#f4f1eb', image='', opacity=18)


def paper_colors(prefs):
    if prefs['paper']<len(PAPERS):
        return PAPERS[prefs['paper']]
    bg=QColor(prefs['color'])
    lum=sum(c*t for c,t in zip((bg.redF(),bg.greenF(),bg.blueF()),(.299,.587,.114)))
    return bg.name(), ('#fffdf7' if lum<.49 else '#271b0f')


def paper_image(path):
    reader=QImageReader(path)
    reader.setAutoTransform(True)
    size=reader.size()
    if size.isValid() and max(size.width(),size.height())>2560:
        reader.setScaledSize(size.scaled(2560,2560,Qt.KeepAspectRatio))
    return reader.read()


class Paper:
    def __init__(self):
        self.path=''
        self.image=QImage()

    def paint(self,p,rect,prefs,style=None):
        box=QRectF(rect)
        if not style or style['background']=='跟随排版':
            bg,ink=paper_colors(prefs)
            path,opacity=prefs['image'],prefs['opacity']
        else:
            bg,ink=style['base'],style['ink']
            path=style['photo'] if style['background']=='图片' else ''
            opacity=style['tint']
        if style and style['background']=='渐变':
            grad=QLinearGradient(box.topLeft(),box.bottomRight())
            grad.setColorAt(0,QColor(bg))
            grad.setColorAt(1,QColor(style['end']))
            p.fillRect(box,grad)
        else:
            p.fillRect(box,QColor(bg))
        if path!=self.path:
            self.path=path
            self.image=paper_image(path) if path else QImage()
        if not self.image.isNull() and opacity and not box.isEmpty():
            im=self.image
            scale=max(box.width()/im.width(),box.height()/im.height())
            width,height=box.width()/scale,box.height()/scale
            crop=QRectF((im.width()-width)/2,(im.height()-height)/2,width,height)
            p.save()
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.setOpacity(opacity/100)
            p.drawImage(box,im,crop)
            p.restore()
        return ink


def clamp(x, a, b):
    return max(a, min(b, x))


def qimage(im):
    rgb = im.convert('RGB') if im.mode != 'RGB' else im
    return QImage(rgb.tobytes(), rgb.width, rgb.height, rgb.width*3, QImage.Format_RGB888).copy()


class TextView(QWidget):
    turn = Signal(int)
    zoom = Signal(int)
    changed = Signal()

    def __init__(self, prefs):
        super().__init__()
        self.prefs = prefs
        self.doc = QTextDocument(self)
        self.paper=Paper()
        self.mini_style=None
        self.doc.setDocumentMargin(0)
        opt = QTextOption()
        opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.doc.setDefaultTextOption(opt)
        self.text = ''
        self.pg = self.anchor = 0
        self.total = 1
        self.h = self.w = 10
        self.x = self.y = self.edge = 0
        self.selection = None
        self.start = None
        self.setCursor(Qt.IBeamCursor)
        self.setFocusPolicy(Qt.StrongFocus)

    def load(self, text, offset=0):
        self.text = text
        self.selection = None
        self.doc.setPlainText(text)
        self.anchor = offset
        self.layout_text()

    def layout_text(self):
        if not self.text:
            return
        pref = self.prefs
        px = pref['px']
        margin = min(105, int(self.width()*pref['margin']/100))
        self.y = 10 if self.height()<470 else 26
        if self.mini_style:
            s=self.mini_style
            safe=math.ceil(line_depth(s,self.devicePixelRatioF())+.30*s['radius']+2)
            margin=max(safe,s['padx'])
            self.y=min(max(safe,s['pady']),max(4,(self.height()-max(90,round(px*pref['line']/100)))//2))
        self.w = max(120, min(self.width()-margin*2, round(px*704/19)))
        self.x = (self.width()-self.w)//2
        self.edge = self.x
        self.h = max(90, self.height()-2*self.y)
        self.doc.setLayoutEnabled(False)
        f = font(px, 600 if pref['bold'] else 400, pref['family'])
        if pref['family']=='Noto Serif SC':
            f.setFamilies(['Georgia','Noto Serif SC','SimSun'])
        f.setHintingPreference(QFont.PreferNoHinting)
        self.doc.setDefaultFont(f)
        self.doc.setPageSize(QSizeF(self.w, self.h))
        c = QTextCursor(self.doc)
        c.select(QTextCursor.Document)
        fmt = QTextBlockFormat()
        fmt.setLineHeight(round(px * pref['line']/100), QTextBlockFormat.FixedHeight.value)
        fmt.setBottomMargin(pref['gap'])
        fmt.setAlignment(Qt.AlignLeft)
        c.setBlockFormat(fmt)
        self.doc.setLayoutEnabled(True)
        self.total = max(1, self.doc.pageCount())
        self.locate(self.anchor)

    def locate(self, anchor):
        if anchor < 0:
            self.jump(self.total - 1)
            return
        pos = clamp(anchor, 0, self.doc.characterCount()-1)
        block = self.doc.findBlock(pos)
        ln = block.layout().lineForTextPosition(pos - block.position())
        y = self.doc.documentLayout().blockBoundingRect(block).top()
        if ln.isValid():
            y += ln.y() + ln.height()*0.45
        self.pg = clamp(int(y // self.h), 0, self.total-1)
        self.anchor = pos
        self.center_page()
        self.changed.emit()
        self.update()

    def first_pos(self):
        pos = self.doc.documentLayout().hitTest(QPointF(0, self.pg*self.h + self.prefs['px']*0.7), Qt.FuzzyHit)
        return max(0, pos)

    def center_page(self):
        """Measure rendered ink once per page, excluding font side bearings and unused lines."""
        if not self.mini_style:
            return
        dpr = self.devicePixelRatioF()
        self.x = (self.width()-self.w)/2
        self.y = (self.height()-self.h)/2
        # Measure on a transparent surface at display resolution. Text is still
        # painted directly on the widget, with the same transform for hit tests.
        scale = min(dpr, (6_000_000/(self.w*self.h))**0.5)
        size = math.ceil(self.w*scale), math.ceil(self.h*scale)
        mask = QImage(*size, QImage.Format_RGBA8888_Premultiplied)
        if mask.isNull():
            return
        mask.fill(Qt.transparent)
        mask.setDevicePixelRatio(scale)
        p = QPainter(mask)
        top = self.pg*self.h
        p.translate(0,-top)
        ctx = QAbstractTextDocumentLayout.PaintContext()
        ctx.clip = QRectF(0,top,self.w,self.h)
        p.setClipRect(ctx.clip)
        self.doc.documentLayout().draw(p,ctx)
        p.end()
        ink = Image.frombuffer('RGBA',size,mask.constBits(),'raw','RGBA',0,1).getbbox()
        if ink:
            l,t,r,b = ink
            self.x = round((self.width()-(l+r)/scale)*dpr/2)/dpr
            self.y = round((self.height()-(t+b)/scale)*dpr/2)/dpr

    def jump(self, target):
        self.pg = clamp(target, 0, self.total-1)
        self.anchor = self.first_pos()
        self.center_page()
        self.changed.emit()
        self.update()

    def step(self, direction):
        if 0 <= self.pg+direction < self.total:
            self.jump(self.pg+direction)
            return True
        return False

    def highlight(self, begin, end):
        self.selection = (begin,end)
        self.locate(begin)

    def paintEvent(self, event):
        p = QPainter(self)
        ink=self.paper.paint(p,self.rect(),self.prefs,self.mini_style)
        p.setRenderHint(QPainter.TextAntialiasing)
        top = self.pg*self.h
        rect = QRectF(0,top,self.w,self.h)
        p.translate(self.x,self.y-top)
        ctx = QAbstractTextDocumentLayout.PaintContext()
        ctx.clip = rect
        ctx.palette.setColor(QPalette.Text, QColor(ink))
        if self.selection:
            sel = QAbstractTextDocumentLayout.Selection()
            c = QTextCursor(self.doc)
            c.setPosition(self.selection[0])
            c.setPosition(self.selection[1], QTextCursor.KeepAnchor)
            sel.cursor = c
            fmt = QTextCharFormat()
            fmt.setBackground(QColor('#f7d787'))
            fmt.setForeground(QColor('#202824'))
            sel.format = fmt
            ctx.selections = [sel]
        p.setClipRect(rect.adjusted(-2,0,2,0))
        self.doc.documentLayout().draw(p,ctx)
        p.end()

    def resizeEvent(self, event):
        self.layout_text()

    def pos_at(self, e):
        pt = e.position() - QPointF(self.x,self.y-self.pg*self.h)
        return max(0,self.doc.documentLayout().hitTest(pt, Qt.FuzzyHit))

    def mousePressEvent(self, e):
        if e.button()==Qt.LeftButton:
            self.start = self.pos_at(e)
            self.selection = None
            self.press = e.position()
            self.update()

    def mouseMoveEvent(self, e):
        if self.start is not None and (e.position()-self.press).manhattanLength()>4:
            self.selection = (self.start, self.pos_at(e))
            self.update()

    def copy(self):
        if self.selection:
            c = QTextCursor(self.doc)
            c.setPosition(self.selection[0])
            c.setPosition(self.selection[1], QTextCursor.KeepAnchor)
            QApplication.clipboard().setText(c.selectedText().replace('\u2029','\n'))

    def mouseReleaseEvent(self, e):
        if e.button()==Qt.LeftButton and self.start is not None:
            self.start = None
            if self.selection is None and (e.position().x()<self.edge or e.position().x()>self.width()-self.edge):
                self.turn.emit(-1 if e.position().x()<self.edge else 1)
        elif e.button()==Qt.RightButton and self.selection:
            menu = QMenu(self)
            menu.addAction('复制所选文字',self.copy)
            menu.exec(e.globalPosition().toPoint())

    def wheelEvent(self, e):
        delta = e.angleDelta().y()
        if delta:
            (self.zoom if e.modifiers() & Qt.ControlModifier else self.turn).emit(-1 if delta>0 else 1)


class PageView(QWidget):
    turn = Signal(int)
    changed = Signal()
    failed = Signal(str)
    toggleFit = Signal()

    def __init__(self, book, record, prefs):
        super().__init__()
        self.book, self.record, self.prefs = book, record, prefs
        self.mini_style=None
        self.paper=Paper()
        self.fit = record.get('fit', 'page')
        self.factor = record.get('factor', 1.)
        self.angle = record.get('angle', 0)
        self.index = -1
        self.source = self.frame = self.lens = self.mark = None
        self.start = None
        self.dx = self.dy = 0.
        self.sx = self.sy = 1.
        self.orig = (1,1)
        self.error = ''
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.render)
        self.setFocusPolicy(Qt.StrongFocus)

    def load(self, index, last=False, restoring=False):
        self.timer.stop()
        self.index = index
        self.mark = self.lens = self.frame = self.source = None
        self.error = ''
        self.dx = self.dy = 0.
        self.orig = (1,1)
        try:
            if self.book.kind == 'pdf':
                with PDF_LOCK:
                    r = self.book.pdf[index].rect
                    self.orig = (r.width, r.height)
            else:
                self.source = self.book.image(index)
                self.orig = self.source.size
            self.render(False)
            self.dx = self.maxx*0.5
            self.dy = self.maxy if last else 0
            if restoring:
                self.dx = self.maxx*self.record.get('panx',0.5)
                self.dy = self.maxy*self.record.get('pany',0)
            self.bound()
        except Exception as e:
            self.error = '这一页无法显示\n'+str(e)[:140]
        self.update()
        self.changed.emit()

    @property
    def maxx(self):
        return max(0.,self.sx-self.width())

    @property
    def maxy(self):
        return max(0.,self.sy-self.height())

    @property
    def x(self):
        return round((self.width()-self.sx)/2) if not self.maxx else -round(self.dx)

    @property
    def y(self):
        return round((self.height()-self.sy)/2) if not self.maxy else -round(self.dy)

    def bound(self):
        self.dx = clamp(self.dx,0,self.maxx)
        self.dy = clamp(self.dy,0,self.maxy)
        self.setCursor(Qt.OpenHandCursor if self.maxx or self.maxy else Qt.ArrowCursor)

    def render(self, keep=True):
        if self.index<0 or (self.book.kind!='pdf' and self.source is None):
            return
        self.timer.stop()
        fx, fy = ((self.width()/2-self.x)/self.sx, (self.height()/2-self.y)/self.sy)
        ow,oh = self.orig if self.angle%180==0 else self.orig[::-1]
        scale = self.width()/ow
        if self.fit == 'page':
            scale = min(scale,self.height()/oh)
        elif self.fit == 'manual':
            scale = self.factor
        dpr = self.devicePixelRatioF()
        scale = min(scale, math.sqrt(15e6/(ow*oh))/dpr, 24000/max(ow,oh)/dpr)
        w,h = max(1,round(ow*scale*dpr)),max(1,round(oh*scale*dpr))
        self.sx,self.sy = w/dpr,h/dpr
        self.scale = scale
        if keep:
            self.dx,self.dy = self.sx*fx-self.width()/2, self.sy*fy-self.height()/2
        self.bound()
        try:
            enhance = self.prefs['enhance']
            src = self.source
            if self.book.kind=='pdf':
                factor = min(2 if enhance else 1, math.sqrt(18e6/(w*h)))
                src = pdf_image(self.book,self.index,scale*dpr*factor)
            im = resize_page(src,(h,w) if self.angle%180 else (w,h),enhance,self.prefs['strength'])
            if self.angle:
                im = im.rotate(-self.angle,expand=True)
            self.frame = qimage(im)
            self.frame.setDevicePixelRatio(dpr)
            self.error = ''
        except Exception as e:
            self.frame = None
            self.error = '渲染失败\n'+str(e)[:140]
        self.update()
        self.changed.emit()

    def set_fit(self, mode):
        self.fit = mode
        self.render(False)
        self.dy,self.dx = 0.,self.maxx/2
        self.update()
        self.changed.emit()

    def zoom(self, direction, at=None):
        pt = at or QPointF(self.width()/2,self.height()/2)
        fx,fy = (pt.x()-self.x)/self.sx,(pt.y()-self.y)/self.sy
        self.factor = clamp(getattr(self,'scale',1.)*(1.22**direction),0.025,10)
        self.fit = 'manual'
        self.render(False)
        self.factor = self.scale
        self.dx,self.dy = fx*self.sx-pt.x(), fy*self.sy-pt.y()
        self.bound()
        self.update()
        self.changed.emit()

    def step(self, d):
        if (self.dy>0.5 and d<0) or (self.dy<self.maxy-0.5 and d>0):
            self.dy += d*self.height()*0.9
            self.bound()
            self.changed.emit()
            self.update()
            return True
        return False

    def event(self,event):
        if event.type()==QEvent.DevicePixelRatioChange and getattr(self,'index',-1)>=0:
            self.timer.start(70)
        return super().event(event)

    def resizeEvent(self,event):
        if self.index>=0:
            if self.fit!='manual':
                self.timer.start(75)
            self.bound()

    def wheelEvent(self,e):
        dy = e.angleDelta().y()
        if not dy:
            return
        d = -1 if dy>0 else 1
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(-d,e.position())
        elif (d<0 and self.dy>0.5) or (d>0 and self.dy<self.maxy-0.5):
            self.dy -= self.height()*0.30*dy/120
            self.bound()
            self.changed.emit()
            self.update()
        else:
            self.turn.emit(d)

    def magnify(self, pt):
        if not self.frame:
            return
        w = int(min(310,self.width()*0.78))
        h = int(min(204,self.height()*0.58))
        x = clamp(pt.x()-w/2, 3, self.width()-w-3)
        y = clamp(pt.y()-h/2, 3, self.height()-h-3)
        ratio = self.devicePixelRatioF()
        zoom = max(2.65, min(4, 1/self.scale))
        fx,fy = (pt.x()-self.x)/self.sx, (pt.y()-self.y)/self.sy
        for _ in range(self.angle//90):
            fx,fy = fy,1-fx
        if not (0 <= fx <= 1 and 0 <= fy <= 1):
            return
        a,b = self.orig
        rw,rh = ((h,w) if self.angle%180 else (w,h))
        rw,rh = rw/self.scale/zoom,rh/self.scale/zoom
        px,py = clamp(a*fx-rw/2,0,max(0,a-rw)),clamp(b*fy-rh/2,0,max(0,b-rh))
        box = (px,py,min(a,px+rw),min(b,py+rh))
        if self.book.kind=='pdf':
            im = pdf_image(self.book,self.index,self.scale*zoom*ratio,box)
        else:
            im = self.source.crop(box)
        if self.angle:
            im = im.rotate(-self.angle,expand=True)
        im = resize_page(im,(int(w*ratio),int(h*ratio)),self.prefs['enhance'],self.prefs['strength'])
        self.lens = (QRectF(x,y,w,h),qimage(im))
        self.update()

    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton:
            self.start = (e.position(),self.dx,self.dy)
            if self.maxx or self.maxy:
                self.setCursor(Qt.ClosedHandCursor)
        elif e.button()==Qt.RightButton:
            self.magnify(e.position())

    def mouseMoveEvent(self,e):
        if e.buttons() & Qt.RightButton:
            self.magnify(e.position())
        elif self.start is not None:
            pt,dx,dy = self.start
            delta = pt-e.position()
            self.dx,self.dy = dx+delta.x(),dy+delta.y()
            self.bound()
            self.update()

    def mouseReleaseEvent(self,e):
        if e.button()==Qt.RightButton:
            self.lens = None
            self.update()
        elif self.start is not None:
            still = (e.position()-self.start[0]).manhattanLength()<4
            self.start = None
            self.bound()
            self.changed.emit()
            if still:
                side = e.position().x()/self.width()
                if side<0.21 or side>0.79:
                    self.turn.emit((-1 if side<0.21 else 1)*(-1 if self.record.get('rtl') else 1))

    def mouseDoubleClickEvent(self,e):
        if e.button()==Qt.LeftButton:
            self.toggleFit.emit()

    def paintEvent(self,e):
        p = QPainter(self)
        if self.mini_style:
            self.paper.paint(p,self.rect(),self.prefs,self.mini_style)
        else:
            p.fillRect(self.rect(),QColor('#262b2a' if self.prefs['paper']==3 else '#e4e7e5'))
        if self.frame:
            p.drawImage(QPointF(self.x,self.y),self.frame)
            if self.mark and not self.angle:
                r = self.mark
                p.fillRect(QRectF(self.x+r.x0*self.scale,self.y+r.y0*self.scale,
                                  r.width*self.scale,r.height*self.scale),QColor(255,188,28,114))
        if self.error:
            p.drawText(self.rect(),Qt.AlignCenter | Qt.TextWordWrap,self.error)
        if self.lens:
            r,img = self.lens
            p.setRenderHint(QPainter.Antialiasing)
            path=QPainterPath()
            path.addRoundedRect(r,8,8)
            p.setClipPath(path)
            p.drawImage(r,img)
            p.setClipping(False)
            p.setPen(QPen(QColor('#146452'),2.5))
            p.drawPath(path)
        p.end()
