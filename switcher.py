"""Search the local bookshelf from a compact reader without opening another window."""
from pathlib import Path

from PySide6.QtCore import Qt, QSize, QRect, QEvent
from PySide6.QtGui import QColor, QFontMetrics
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QLineEdit, QListWidget, QListWidgetItem,
                              QStyle, QStyledItemDelegate, QVBoxLayout)
from appearance import button, font, icon, label, row


class BookRow(QStyledItemDelegate):
    def paint(self, painter, option, index):
        path = index.data(Qt.UserRole)
        book = self.parent().lib.books[path]
        painter.save()
        painter.setRenderHint(painter.RenderHint.Antialiasing)
        r = option.rect.adjusted(0, 1, 0, -1)
        painter.setClipRect(r)
        painter.setPen(Qt.NoPen)
        if option.state & QStyle.State_MouseOver:
            painter.setBrush(QColor('#f0ece4'))
            painter.drawRoundedRect(r, 5, 5)
        elif option.state & QStyle.State_Selected:
            painter.setBrush(QColor('#e2eee8'))
            painter.drawRoundedRect(r, 5, 5)
        left = QRect(r.x()+6, r.center().y()-10, 41, 21)
        painter.setBrush(QColor('#ece8e0'))
        painter.drawRoundedRect(left, 4, 4)
        painter.setPen(QColor('#6c5941'))
        painter.setFont(font(11, 600))
        painter.drawText(left, Qt.AlignCenter, book['ext'])
        right = QRect(r.right()-52, r.y(), 45, r.height())
        painter.setFont(font(12))
        painter.setPen(QColor('#60746b'))
        progress = min(100, int(book.get('progress', 0)*100))
        painter.drawText(right, Qt.AlignVCenter | Qt.AlignRight,
                         f'{progress}%' if book.get('opened') else '未读')
        text = r.adjusted(55, 0, -54, 0)
        face = font(14)
        painter.setFont(face)
        painter.setPen(QColor('#302b24'))
        title = QFontMetrics(face).elidedText(book['title'], Qt.ElideRight, text.width())
        painter.drawText(text, Qt.AlignVCenter | Qt.AlignLeft, title)
        painter.restore()


class BookSwitcher(QFrame):
    def __init__(self, mini):
        super().__init__(mini.win)
        self.mini = mini
        self.lib = mini.win.lib
        self.hide()
        self.setObjectName('bookSwitcher')
        self.setStyleSheet("""
            QFrame#bookSwitcher {background:#fcfbf8;border:1px solid #d5cec2;border-radius:10px;}
            QListWidget {background:transparent;border:none;padding:0;}
            QListWidget::item {padding:0;}
            QLineEdit {font-size:13px;padding:2px 4px;}
        """)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(9,9,9,8)
        layout.setSpacing(5)
        header,h=row(32,gap=3)
        self.search=QLineEdit()
        self.search.setFixedHeight(31)
        self.search.setMinimumWidth(60)
        self.search.addAction(icon('search','#70634e'), QLineEdit.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText('搜索书名或格式')
        self.search.textChanged.connect(self.refresh)
        self.search.returnPressed.connect(self.choose)
        self.search.installEventFilter(self)
        h.addWidget(self.search,1)
        self.open_file=button('', 'folder', '打开本地图书  Ctrl+O', self.pick, height=30)
        h.addWidget(self.open_file)
        h.addWidget(button('', 'close', '返回阅读  Esc', self.dismiss,height=30))
        layout.addWidget(header)
        self.list=QListWidget()
        self.list.setItemDelegate(BookRow(self))
        self.list.setMouseTracking(True)
        self.list.setUniformItemSizes(True)
        self.list.setCursor(Qt.PointingHandCursor)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list.itemClicked.connect(self.choose)
        self.list.itemActivated.connect(self.choose)
        self.list.setFocusPolicy(Qt.NoFocus)
        layout.addWidget(self.list,1)
        self.empty=label('',13,False,'#786d60')
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        layout.addWidget(self.empty,1)

    def arrange(self):
        w=self.mini.win
        width=min(404,w.width()-16)
        rows=max(2,min(8,(w.height()-16-56)//38))
        height=56+rows*38
        self.setGeometry((w.width()-width)//2,8,width,height)
        self.raise_()

    def display(self):
        if not self.mini.view:
            return
        self.mini.bar.hide()
        self.mini.delay.stop()
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.arrange()
        self.refresh()
        self.show()
        self.search.setFocus()

    def dismiss(self):
        self.hide()
        if self.mini.view:
            self.mini.view.setFocus()

    def pick(self):
        self.dismiss()
        self.mini.win.pick()

    def refresh(self):
        if not self.mini.view:
            return
        q=self.search.text().strip().casefold()
        data=self.lib.books
        paths=[p for p,b in data.items() if p!=self.mini.view.path
               and (not q or q in (b['title']+' '+b['ext']+' '+Path(p).name).casefold())]
        paths.sort(key=lambda p:(data[p].get('opened',0),data[p]['added']),reverse=True)
        self.list.clear()
        self.list.setVisible(bool(paths))
        self.empty.setVisible(not paths)
        self.empty.setText('没找到匹配的图书' if q else '书架上只有这一本书。点上方文件夹打开新书。')
        for path in paths:
            item=QListWidgetItem()
            item.setSizeHint(QSize(100,38))
            item.setToolTip(path)
            item.setData(Qt.UserRole,path)
            self.list.addItem(item)
        if paths:
            self.list.setCurrentRow(0)
            self.list.scrollToTop()

    def eventFilter(self,obj,event):
        if obj is self.search and event.type()==QEvent.KeyPress and event.key() in (Qt.Key_Up,Qt.Key_Down):
            if self.list.count():
                delta=1 if event.key()==Qt.Key_Down else -1
                self.list.setCurrentRow(max(0,min(self.list.count()-1,self.list.currentRow()+delta)))
            return True
        return super().eventFilter(obj,event)

    def choose(self,item=None):
        if self.isHidden():
            return
        item=item or self.list.currentItem()
        if item is not None:
            path=item.data(Qt.UserRole)
            self.dismiss()
            self.mini.win.open(path)
