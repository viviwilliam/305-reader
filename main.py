from __future__ import annotations

import json
import os
import sys
import traceback
import zlib
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QByteArray, QTranslator, QLibraryInfo, QLocale
from PySide6.QtGui import QColor, QPalette, QFontMetrics
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QMainWindow, QStackedWidget, QTabBar, QWidget,
                              QVBoxLayout, QFileDialog, QMessageBox, QDialog, QLabel)
from appearance import CSS, icon, shortcut, button, row, label
from books import open_book, FORMATS, IMAGES, by_number
from reader import Reader
from mini import MiniMode
from library import Library, Shelf, HOME, DB

NAME='305 阅读室'


def setup():
    app=QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(NAME)
    app.setStyle('Fusion')
    light=app.style().standardPalette()
    for role, color in ((QPalette.Window,'#f8f9f6'),(QPalette.WindowText,'#203731'),
                        (QPalette.Base,'white'),(QPalette.Text,'#203731'),(QPalette.Highlight,'#146452'),
                        (QPalette.HighlightedText,'white'),(QPalette.Button,'#f5f7f5'),(QPalette.ButtonText,'#203731')):
        light.setColor(role,QColor(color))
    app.setPalette(light)
    app.setStyleSheet(CSS)
    app.setWindowIcon(icon('logo'))
    app.translation=QTranslator(app)
    if app.translation.load('qtbase_zh_CN',QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(app.translation)
    return app


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.lib=Library()
        self.lib.error.connect(lambda msg:QMessageBox.warning(self,'保存失败',msg))
        self.setMinimumSize(355,266)
        self.resize(990,730)
        self.setWindowTitle(NAME)
        self.setAcceptDrops(True)
        if self.lib.data.get('geometry'):
            self.restoreGeometry(QByteArray.fromBase64(self.lib.data['geometry'].encode()))
        base=QWidget()
        base.setObjectName('base')
        self.setCentralWidget(base)
        layout=QVBoxLayout(base)
        layout.setSpacing(0)
        layout.setContentsMargins(0,0,0,0)
        self.tabs=QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.setTabsClosable(True)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.ElideRight)
        self.tabs.setDrawBase(False)
        self.tabs.hide()
        layout.addWidget(self.tabs)
        self.deck=QStackedWidget()
        layout.addWidget(self.deck,1)
        self.shelf=Shelf(self)
        self.deck.addWidget(self.shelf)
        self.tabs.currentChanged.connect(self.show_tab)
        self.tabs.tabBarClicked.connect(self.reopen_tab)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.changing=False
        self.mini=MiniMode(self)
        for key,fn in [('Ctrl+O',self.pick),('Ctrl+W',self.close_active),('F11',self.fullscreen),('F1',self.help),
                       ('Escape',self.escape),('Ctrl+Tab',self.next_tab),('Ctrl+B',self.bookshelf)]:
            shortcut(self,key,fn)

    @property
    def current(self):
        return self.deck.currentWidget() if self.deck.currentIndex()>0 else None

    def sync_tabs(self):
        self.tabs.setVisible(self.tabs.count()>(1 if self.current else 0) and not self.mini.view)

    def reopen_tab(self,i):
        if self.current is None and i==self.tabs.currentIndex() and i>=0:
            self.show_tab(i)

    def show_tab(self,i):
        if self.changing or i<0:
            return
        if self.mini.view:
            self.mini.change_book(self.deck.widget(i+1))
        self.deck.setCurrentIndex(i+1)
        v=self.current
        self.sync_tabs()
        if v:
            self.setWindowTitle(v.record['title']+'  —  '+NAME)
            self.centralWidget().layout().activate()
            v.root.activate()
            v.activate()
            if self.mini.view:
                self.mini.update_tools()
                self.mini.arrange()

    def bookshelf(self):
        if self.mini.view:
            self.mini.toggle_books()
        else:
            self.home()

    def next_tab(self):
        if self.mini.view and self.tabs.count()==1:
            self.mini.toggle_books()
            return
        if self.tabs.count():
            self.tabs.setCurrentIndex((self.tabs.currentIndex()+1)%self.tabs.count())
            if not self.current:
                self.show_tab(self.tabs.currentIndex())

    def close_tab(self,i):
        if i<0 or i>=self.tabs.count():
            return
        if self.tabs.count()==1:
            self.mini.leave()
        active=self.current
        self.changing=True
        view=self.deck.widget(i+1)
        if view.page:
            view.page.timer.stop()
        self.deck.removeWidget(view)
        self.tabs.removeTab(i)
        view.book.close()
        view.deleteLater()
        self.changing=False
        if self.tabs.count() and active:
            self.show_tab(self.tabs.currentIndex())
        else:
            self.home()

    def close_active(self):
        if self.current:
            self.close_tab(self.tabs.currentIndex())

    def initial_dir(self):
        p=self.lib.data.get('lastdir','')
        if p and Path(p).is_dir():
            return p
        return 'D:/books' if Path('D:/books').exists() else str(Path.home())

    def pick(self):
        if self.mini.view:
            self.mini.switcher.dismiss()
        patterns=' '.join('*'+x for x in sorted(FORMATS))
        files,_=QFileDialog.getOpenFileNames(self,'打开或添加图书',self.initial_dir(),
            f'支持的图书和漫画 ({patterns});;小说 (*.txt *.epub *.mobi *.md);;PDF (*.pdf);;漫画 (*.cbz *.zip *.jpg *.jpeg *.png *.webp)')
        if files:
            self.lib.data['lastdir']=str(Path(files[0]).parent)
            self.add_files(files)

    def folder(self):
        p=QFileDialog.getExistingDirectory(self,'加入此文件夹下的图书',self.initial_dir())
        if p:
            self.add_folder(Path(p))

    def comic_folder(self):
        p=QFileDialog.getExistingDirectory(self,'选择包含漫画图片的文件夹',self.initial_dir())
        if p:
            self.open(p)

    def add_folder(self,p):
        files=[f for f in p.iterdir() if f.is_file() and f.suffix.lower() in FORMATS-IMAGES]
        if any(f.suffix.lower() in IMAGES for f in p.iterdir()):
            files.append(p)
        if not files:
            QMessageBox.information(self,'未找到图书','请选择直接包含图书或漫画图片的文件夹。')
            return
        self.add_files(sorted(files,key=by_number))

    def add_files(self,files):
        if len(files)==1:
            self.open(files[0])
        elif files:
            n=self.lib.add(files)
            if not self.mini.view:
                self.home()
            self.shelf.search.clear()
            self.shelf.filter(0)
            self.lib.save()
            QMessageBox.information(self,'已加入书架',f'新增 {n} 本，已跳过 {len(files)-n} 本重复图书。')
            if self.mini.view:
                self.mini.switcher.display()

    def open(self,path):
        path=os.path.abspath(path)
        for i in range(self.tabs.count()):
            if os.path.normcase(self.tabs.tabData(i))==os.path.normcase(path):
                if i==self.tabs.currentIndex():
                    self.show_tab(i)
                else:
                    self.tabs.setCurrentIndex(i)
                return
        if not Path(path).exists():
            QMessageBox.warning(self,'找不到原文件',f'文件可能已被移动。请重新添加新位置的图书。\n\n{path}')
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            b=open_book(path,self.lib.books.get(path,{}).get('encoding','自动'))
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self,'无法打开图书',f'{Path(path).name}\n\n{e}')
            return
        QApplication.restoreOverrideCursor()
        self.lib.add([path])
        view=Reader(self,path,b)
        self.deck.addWidget(view)
        self.changing=True
        title=self.lib.books[path]['title']
        i=self.tabs.addTab(QFontMetrics(self.tabs.font()).elidedText(title,Qt.ElideRight,164))
        self.tabs.setTabData(i,path)
        self.tabs.setTabToolTip(i,path)
        self.tabs.setCurrentIndex(i)
        self.changing=False
        self.show_tab(i)

    def remove(self,path):
        if QMessageBox.question(self,'移除图书','从书架移除《'+self.lib.books[path]['title']+'》以及本程序保存的阅读进度和书签？\n\n原文件会保留。',
                                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        for i in range(self.tabs.count()):
            if self.tabs.tabData(i)==path:
                self.close_tab(i)
                break
        self.lib.books.pop(path,None)
        self.lib.save()
        self.shelf.refresh()

    def home(self):
        self.mini.leave()
        if self.current:
            self.current.status()
        self.deck.setCurrentIndex(0)
        self.setWindowTitle(NAME)
        self.sync_tabs()
        self.shelf.refresh()
        self.lib.save()

    def escape(self):
        v=self.current
        if not self.mini.switcher.isHidden():
            self.mini.switcher.dismiss()
        elif self.mini.view:
            self.mini.leave()
        elif v and v.findbar.isVisible():
            v.hide_find()
        elif self.isFullScreen():
            self.fullscreen()
        elif v:
            self.home()
        else:
            self.shelf.search.clear()

    def fullscreen(self):
        self.mini.leave()
        if self.isFullScreen():
            self.showMaximized() if getattr(self,'wasmax',False) else self.showNormal()
        else:
            self.wasmax=self.isMaximized()
            self.showFullScreen()

    def help(self):
        QMessageBox.information(self,'305 阅读室 · 操作说明',
            'Ctrl+O 打开图书，可多选或拖入文件。右键封面可收藏或移除。\n'
            'Esc 返回书架　Ctrl+W 关书　Ctrl+Tab 切换图书\n'
            '← → 翻页　空格 / 滚轮 逐屏读　Ctrl+← / → 切章节\n'
            'Ctrl+L 目录与书签　Ctrl+D 添加书签　Ctrl+G 跳转\n'
            'Ctrl+F 查找文字　F11 全屏\n'
            'Tab / F8 切换纯净小窗，Esc 复原。鼠标移到小窗顶部，显示复原、排版、置顶、最小化和关闭。拖动中间的点阵移窗，拖动边缘调整大小。\n\n'
            '小窗换书　点击书本图标或按 Ctrl+B 搜索其他图书，按 Esc 收起列表。Ctrl+Tab 可在已打开的书之间切换。\n'
            '小窗外观　点击调色盘或按 Ctrl+Shift+M，设置线条、圆角、底色、图片和文字，支持保存自己的搭配。\n\n'
            '小说　按 A 调字体、字号、行距和纸张。TXT 编码在「…」中切换。\n'
            '漫画　E 增强，W 或双击切换适宽与整页，按住鼠标右键局部放大，左键拖动。Ctrl+滚轮缩放。\n'
            'PDF　从「…」切换文字重排。扫描页和图片可用增强及放大镜。\n\n'
            '所有图书在原位置读取。书架和设置保存在本机。')

    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self,event):
        self.receive([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])
        event.acceptProposedAction()

    def receive(self,paths,mini=False):
        valid=[]
        for p in paths:
            if Path(p).is_dir():
                self.add_folder(Path(p))
            elif Path(p).suffix.lower() in FORMATS:
                valid.append(p)
        self.add_files(valid)
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
        if mini and self.current and not self.mini.view:
            self.mini.enter()

    def closeEvent(self,event):
        if self.mini.view:
            self.mini.remember()
            self.lib.data['geometry']=bytes(self.mini.saved_geometry.toBase64()).decode()
        elif not self.isFullScreen():
            self.lib.data['geometry']=bytes(self.saveGeometry().toBase64()).decode()
        self.shelf.pool.clear()
        self.shelf.pool.waitForDone()
        for i in range(1,self.deck.count()):
            view=self.deck.widget(i)
            if view.page:
                view.page.timer.stop()
            view.book.close()
        self.lib.save()
        event.accept()


def run():
    app=setup()
    key='Room305-'+str(zlib.crc32(str(HOME).encode()))
    args=[os.path.abspath(p) for p in sys.argv[1:] if p!='--mini' and os.path.exists(p)]
    mini='--mini' in sys.argv[1:]
    peer=QLocalSocket()
    peer.connectToServer(key)
    if peer.waitForConnected(300):
        peer.write(json.dumps({'paths':args,'mini':True} if mini else args).encode()+b'\n')
        peer.waitForBytesWritten(1500)
        peer.disconnectFromServer()
        return 0
    server=QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    server.listen(key)
    win=Window()
    def request():
        sock=server.nextPendingConnection()
        def handle():
            if sock.canReadLine():
                files=json.loads(bytes(sock.readLine()))
                sock.deleteLater()
                if isinstance(files,dict):
                    win.receive(files['paths'],files.get('mini',False))
                else:
                    win.receive(files)
        sock.readyRead.connect(handle)
        handle()
    server.newConnection.connect(request)
    win.show()
    if args:
        QTimer.singleShot(0,lambda:win.receive(args,mini))
    return app.exec()


if __name__=='__main__':
    sys.exit(run())
