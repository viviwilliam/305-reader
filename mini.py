"""One window owns the borderless state. The floating controls never occupy page space."""
from PySide6.QtCore import QObject, Qt, QEvent, QRect, QPoint, QSize, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QWidget, QFrame, QHBoxLayout, QLineEdit, QLabel
from appearance import button, icon
from frames import Border, GOLD, PRESETS
from mini_style import StyleDialog
from switcher import BookSwitcher


class Handle(QWidget):
    def __init__(self, parent, cursor, edges=None):
        super().__init__(parent)
        self.setCursor(cursor)
        self.edges=edges
        self.origin=None
        self.setMouseTracking(True)

    def mousePressEvent(self, e):
        if e.button()!=Qt.LeftButton:
            return
        w=self.window()
        h=w.windowHandle()
        ok=h.startSystemResize(self.edges) if self.edges else h.startSystemMove()
        if not ok:
            self.origin=(e.globalPosition().toPoint(),w.geometry())

    def mouseMoveEvent(self, e):
        if not self.origin or not e.buttons() & Qt.LeftButton:
            return
        w=self.window()
        old,rect=self.origin
        delta=e.globalPosition().toPoint()-old
        if not self.edges:
            w.move(rect.topLeft()+delta)
            return
        r=QRect(rect)
        if self.edges & Qt.LeftEdge:
            r.setLeft(min(r.right()-w.minimumWidth()+1,r.left()+delta.x()))
        if self.edges & Qt.TopEdge:
            r.setTop(min(r.bottom()-w.minimumHeight()+1,r.top()+delta.y()))
        if self.edges & Qt.RightEdge:
            r.setRight(max(r.left()+w.minimumWidth()-1,r.right()+delta.x()))
        if self.edges & Qt.BottomEdge:
            r.setBottom(max(r.top()+w.minimumHeight()-1,r.bottom()+delta.y()))
        w.setGeometry(r)

    def mouseReleaseEvent(self,e):
        self.origin=None


class MiniMode(QObject):
    def __init__(self, win):
        super().__init__(win)
        self.win=win
        self.view=None
        self.saved_geometry=None
        first=PRESETS['白纸细金'] if win.lib.prefs['paper']==0 and not win.lib.prefs['image'] else GOLD
        self.style_data={**GOLD,**win.lib.data.get('mini_style',first)}
        self.border=Border(win)
        self.switcher=BookSwitcher(self)
        self.bar=QFrame(win)
        self.bar.hide()
        self.bar.setObjectName('miniBar')
        self.bar.setStyleSheet("""
            QFrame#miniBar {background:#faf9f7; border:1px solid #d6d1c9; border-radius:9px;}
            QPushButton {font-size:13px; color:#392e23; border-radius:5px; padding:0 6px;}
            QPushButton#square {padding:0;}
            QPushButton:hover {background:#eae7e2;}
            QPushButton:checked {background:#dbd4c9;}
            QPushButton#exitMini:hover {background:#f2ccc1;}
        """)
        h=QHBoxLayout(self.bar)
        h.setContentsMargins(5,4,5,4)
        h.setSpacing(1)
        self.restore=button(' 复原','restore','恢复原来的窗口  Esc / Tab / F8',self.leave,height=30)
        self.books=button(' 换书','book','小窗换书  Ctrl+B',self.toggle_books,height=30)
        self.style=button('','font','排版与背景  A',self.settings,height=30)
        self.customize=button(' 外观','palette','小窗外观  Ctrl+Shift+M',self.edit_style,height=30)
        self.pin=button('','pin','保持窗口置顶',self.pin_window,height=30)
        self.pin.setCheckable(True)
        self.grip=Handle(self.bar,Qt.SizeAllCursor)
        self.grip.setToolTip('按住拖动窗口，双击复原')
        self.grip.setMinimumWidth(28)
        layout=QHBoxLayout(self.grip)
        layout.setContentsMargins(0,0,0,0)
        dots=QLabel()
        dots.setPixmap(icon('grip','#938879').pixmap(20,20))
        dots.setAttribute(Qt.WA_TransparentForMouseEvents)
        layout.addWidget(dots,0,Qt.AlignCenter)
        self.grip.mouseDoubleClickEvent=lambda e:self.leave()
        self.minimize=button('','minus','最小化',win.showMinimized,height=30)
        self.close=button('','close','保存进度并关闭阅读器',win.close,style='exitMini',height=30)
        h.addWidget(self.restore)
        h.addWidget(self.books)
        h.addWidget(self.style)
        h.addWidget(self.customize)
        h.addWidget(self.pin)
        h.addWidget(self.grip,1)
        h.addWidget(self.minimize)
        h.addWidget(self.close)
        self.edges=[]
        for edge,cursor in ((Qt.LeftEdge,Qt.SizeHorCursor),(Qt.RightEdge,Qt.SizeHorCursor),
                (Qt.TopEdge,Qt.SizeVerCursor),(Qt.BottomEdge,Qt.SizeVerCursor),
                (Qt.TopEdge|Qt.LeftEdge,Qt.SizeFDiagCursor),(Qt.BottomEdge|Qt.RightEdge,Qt.SizeFDiagCursor),
                (Qt.TopEdge|Qt.RightEdge,Qt.SizeBDiagCursor),(Qt.BottomEdge|Qt.LeftEdge,Qt.SizeBDiagCursor)):
            handle=Handle(win,cursor,edge)
            handle.hide()
            self.edges.append(handle)
        self.watch=QTimer(self)
        self.watch.setInterval(65)
        self.watch.timeout.connect(self.check_pointer)
        self.delay=QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.bar.hide)
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, e):
        w=self.win
        kind=e.type()
        if self.view and obj is w and kind in (QEvent.Resize,QEvent.DevicePixelRatioChange):
            self.arrange()
        if self.view and not self.switcher.isHidden() and kind==QEvent.MouseButtonPress:
            if isinstance(obj,QWidget) and obj.window() is w and not self.switcher.geometry().contains(w.mapFromGlobal(e.globalPosition().toPoint())):
                self.switcher.dismiss()
                return True
        if kind not in (QEvent.KeyPress,QEvent.ShortcutOverride):
            return False
        if not isinstance(obj,QWidget) or obj.window() is not w or not w.current:
            return False
        if e.modifiers()!=Qt.NoModifier or QApplication.activeModalWidget() or QApplication.activePopupWidget():
            return False
        key=e.key()
        if key not in (Qt.Key_F8,Qt.Key_Tab) and not (self.view and key==Qt.Key_Escape):
            return False
        if key==Qt.Key_Tab and isinstance(obj,QLineEdit) and not self.view:
            return False
        e.accept()
        if kind==QEvent.KeyPress and not e.isAutoRepeat():
            if key==Qt.Key_Escape and not self.switcher.isHidden():
                self.switcher.dismiss()
            else:
                self.toggle()
        return True

    def arrange(self):
        w,h=self.win.width(),self.win.height()
        self.border.fit(self.style_data)
        b=min(420,w-16)
        self.restore.setText(' 复原' if w>=312 else '')
        self.restore.setFixedWidth(64 if w>=312 else 30)
        self.books.setText(' 换书' if w>=345 else '')
        self.books.setFixedWidth(64 if w>=345 else 30)
        self.customize.setText(' 外观' if w>=380 else '')
        self.customize.setFixedWidth(64 if w>=380 else 30)
        self.bar.setGeometry((w-b)//2,7,b,40)
        c=max(8,int(self.style_data['radius']*.40)+3)
        for handle,rect in zip(self.edges,[
                (0,c,5,h-2*c),(w-5,c,5,h-2*c),(c,0,w-2*c,5),(c,h-5,w-2*c,5),
                (0,0,c,c),(w-c,h-c,c,c),(w-c,0,c,c),(0,h-c,c,c)]):
            handle.setGeometry(*rect)
            handle.raise_()
        self.bar.raise_()
        if not self.switcher.isHidden():
            self.switcher.arrange()

    def toggle_books(self):
        if self.switcher.isHidden():
            self.switcher.display()
        else:
            self.switcher.dismiss()

    def bind_reader(self,v):
        self.view=v
        v.hide_find()
        v.top.hide()
        v.bottom.hide()
        v.txt.mini_style=self.style_data
        if v.page:
            v.page.mini_style=self.style_data

    def unbind_reader(self):
        v=self.view
        self.view=None
        v.txt.mini_style=None
        if v.page:
            v.page.mini_style=None
            v.page.update()
        v.top.show()
        v.bottom.show()

    def change_book(self,v):
        self.switcher.hide()
        self.bar.hide()
        self.view.status()
        self.win.lib.save()
        if v is not self.view:
            self.unbind_reader()
            self.bind_reader(v)

    def update_tools(self):
        self.style.setIcon(icon('font' if self.view.reading_text else 'wide'))
        self.style.setToolTip('排版与背景  A' if self.view.reading_text else '切换整页与适宽  W')

    def apply_style(self,values,force=False):
        before=self.style_data
        self.style_data=dict(values)
        if not self.view:
            return
        self.win.setWindowOpacity(values['alpha']/100)
        layout_keys=('line','weight','radius','padx','pady')
        v=self.view
        v.txt.mini_style=self.style_data
        if force or any(before[k]!=values[k] for k in layout_keys):
            v.txt.layout_text()
        v.txt.update()
        if v.page:
            v.page.mini_style=self.style_data
            v.page.update()
        self.arrange()

    def edit_style(self):
        self.bar.hide()
        dialog=StyleDialog(self)
        room=self.win.screen().availableGeometry()
        host=self.win.frameGeometry()
        x=host.right()+14
        if x+dialog.width()>room.right():
            x=host.left()-dialog.width()-14
        if x<room.left():
            x=room.center().x()-dialog.width()//2
        y=min(room.bottom()-dialog.height()-48,max(room.top()+32,host.top()))
        dialog.move(x,max(room.top()+8,y))
        dialog.exec()
        dialog.deleteLater()
        if self.view:
            self.view.setFocus()

    def check_pointer(self):
        if not self.view or not self.switcher.isHidden() or self.win.isMinimized() or QApplication.activeModalWidget():
            self.bar.hide()
            return
        pt=QCursor.pos()
        local=self.win.mapFromGlobal(pt)
        within=self.win.rect().contains(local)
        if within and local.y() < (59 if self.bar.isVisible() else 23):
            if self.bar.isVisible() or not QApplication.mouseButtons():
                self.delay.stop()
                if self.bar.isHidden():
                    self.bar.show()
                    self.bar.raise_()
                return
        if self.bar.isVisible() and not self.delay.isActive() and not QApplication.mouseButtons():
            self.delay.start(300)

    def settings(self):
        if self.view.reading_text:
            self.view.style_dialog()
        else:
            self.view.toggle_fit()

    def pin_window(self):
        rect=self.win.geometry()
        self.win.setWindowFlag(Qt.WindowStaysOnTopHint,self.pin.isChecked())
        self.win.setGeometry(rect)
        self.win.show()
        self.border.fit(self.style_data,True)
        self.arrange()
        self.win.activateWindow()
        self.view.setFocus()

    def toggle(self):
        if self.view:
            self.leave()
        elif self.win.current:
            self.enter()

    def enter(self):
        w=self.win
        v=w.current
        if not v or self.view:
            return
        self.saved_geometry=w.saveGeometry()
        self.flags=w.windowFlags()
        self.old_min=w.minimumSize()
        room=w.screen().availableGeometry()
        center=w.geometry().center()
        last=w.lib.data.get('mini_rect')
        if last:
            target=QRect(*last)
            if not target.intersects(room):
                target.moveCenter(center)
        else:
            target=QRect(0,0,min(w.width(),480),min(w.height(),423))
            target.moveCenter(center)
        target.setWidth(max(278,min(room.width(),target.width())))
        target.setHeight(max(155,min(room.height(),target.height())))
        target.moveLeft(max(room.left(),min(target.left(),room.right()-target.width()+1)))
        target.moveTop(max(room.top(),min(target.top(),room.bottom()-target.height()+1)))
        self.bind_reader(v)
        w.sync_tabs()
        self.pin.setChecked(False)
        self.update_tools()
        w.hide()
        w.setWindowState(Qt.WindowNoState)
        w.setWindowFlags(self.flags | Qt.FramelessWindowHint)
        w.setMinimumSize(278,155)
        w.setGeometry(target)
        for handle in self.edges:
            handle.show()
        w.show()
        self.apply_style(self.style_data,True)
        w.lib.data.setdefault('mini_style',dict(self.style_data))
        w.lib.defer()
        w.activateWindow()
        v.setFocus()
        self.watch.start()

    def remember(self):
        if self.view and not self.win.isMinimized() and not self.win.isMaximized():
            self.win.lib.data['mini_rect']=list(self.win.geometry().getRect())
            self.win.lib.defer()

    def leave(self):
        if self.view is None:
            return
        w,v=self.win,self.view
        self.remember()
        self.switcher.hide()
        self.watch.stop()
        self.delay.stop()
        self.bar.hide()
        for handle in self.edges:
            handle.hide()
        w.hide()
        self.border.reset()
        w.setWindowOpacity(1.)
        self.unbind_reader()
        w.setWindowFlags(self.flags)
        w.setMinimumSize(self.old_min)
        w.sync_tabs()
        w.restoreGeometry(self.saved_geometry)
        w.show()
        v.txt.layout_text()
        w.activateWindow()
        v.setFocus()
