"""Compact reader appearance. Width is in display pixels, dimensions in logical pixels."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import QWidget


GOLD = dict(line='实线', stroke='#c29a43', weight=1.0, radius=18, padx=25, pady=16,
            background='跟随排版', base='#ffffff', end='#f0e6d1', ink='#291a0a',
            photo='', tint=20, alpha=100)

PRESETS = {
    '白纸细金': dict(GOLD,background='纯色'),
    '松绿双线': dict(GOLD,background='纯色',base='#f1f5ec',line='双线',radius=12,
                     stroke='#59816c',ink='#213e30',padx=28,pady=20),
    '暮色浅金': dict(GOLD,background='渐变',base='#272a32',end='#191f25',ink='#f6e9ce',
                     stroke='#e0bb75',radius=22),
    '晴空点线': dict(GOLD,background='渐变',base='#ffffff',end='#e7f2fa',ink='#18364d',
                     stroke='#6491ad',line='点线',weight=2.0,radius=24),
    '素白无框': dict(GOLD,background='纯色',line='无边框',radius=0),
    '跟随排版': dict(GOLD,line='无边框',radius=0),
}


def line_depth(style,dpr):
    if style['line']=='无边框':
        return 0
    width=style['weight']/dpr
    return 2*width+3 if style['line']=='双线' else width


def draw_border(p, area, style):
    kind=style['line']
    if kind=='无边框':
        return
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    dpr=p.device().devicePixelRatioF()
    width=style['weight']/dpr
    edge=max(width,1/dpr)/2
    pen=QPen(QColor(style['stroke']))
    pen.setWidthF(width)
    pen.setJoinStyle(Qt.RoundJoin)
    if kind=='虚线':
        pen.setCapStyle(Qt.FlatCap)
        pen.setDashPattern([max(3,6/width),max(2,4/width)])
    elif kind=='点线':
        pen.setCapStyle(Qt.RoundCap)
        pen.setDashPattern([0.01,max(2.4,3.5/width)])
    p.setBrush(Qt.NoBrush)
    p.setPen(pen)
    def rect(offset):
        radius=max(0.,style['radius']-offset)
        box=QRectF(area).adjusted(offset,offset,-offset,-offset)
        p.drawRoundedRect(box,radius,radius)
    rect(edge)
    if kind=='双线':
        rect(edge+width+3)
    p.restore()


class Border(QWidget):
    def __init__(self,parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.NoFocus)
        self.style_data=GOLD
        self.last_mask=None
        self.hide()

    def fit(self,style,force=False):
        w=self.parentWidget()
        self.setGeometry(w.rect())
        self.style_data=style
        radius=style['radius']
        stamp=(w.width(),w.height(),radius,w.devicePixelRatioF())
        if self.last_mask!=stamp or force:
            self.last_mask=stamp
            if radius:
                curved=QPainterPath()
                curved.addRoundedRect(QRectF(w.rect()),radius,radius)
                w.setMask(QRegion(curved.toFillPolygon().toPolygon()))
            else:
                w.clearMask()
        self.show()
        self.raise_()
        self.update()

    def reset(self):
        self.hide()
        self.last_mask=None
        self.parentWidget().clearMask()

    def paintEvent(self,event):
        p=QPainter(self)
        draw_border(p,self.rect(),self.style_data)
        p.end()
