import re
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal, QPointF
from PySide6.QtGui import QFontDatabase, QFontMetrics, QColor
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QStackedLayout, QHBoxLayout, QFormLayout,
                              QLineEdit, QMenu, QDialog, QSlider, QSpinBox, QDoubleSpinBox, QCheckBox,
                              QComboBox, QMessageBox, QListWidget, QListWidgetItem, QInputDialog, QSizePolicy,
                              QColorDialog, QFileDialog)
from appearance import label, button, icon, row, shortcut, menu_at, INK, MUTED, ACCENT
from books import PDF_LOCK, open_book
from views import PageView, TextView, PAPERS, clamp, DEFAULTS, paper_colors, paper_image


def utf16pos(s,k):
    return len(s[:k].encode('utf-16-le'))//2


class Reader(QWidget):
    def __init__(self,win,path,book):
        super().__init__()
        self.win, self.path, self.book = win,path,book
        self.record = win.lib.books[path]
        self.prefs = win.lib.prefs
        self.text = book.kind=='text'
        self.index = clamp(self.record.get('index',0),0,book.count-1)
        if 'index' not in self.record and book.kind=='comic' and book.path in book.pages:
            self.index = book.pages.index(book.path)
        self.flow = False
        self.loading = True
        self.active = False
        self.last_search = None
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0,0,0,0)
        self.root.setSpacing(0)
        self.top,t = row(44,(7,0,6,0),2,True)
        self.root.addWidget(self.top)
        self.back = button('书架','back','返回书架  Esc',win.home)
        t.addWidget(self.back)
        self.contents = button('','list','目录和书签  Ctrl+L',self.directory)
        t.addWidget(self.contents)
        self.title = label('',13,False,MUTED)
        self.title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        t.addWidget(self.title,1)
        self.fit_btn=button('','wide','切换适宽与整页  W',self.toggle_fit)
        self.enhance_btn=button('增强','enhance','高清增强  E\n高质量缩放、边缘锐化和对比度增强',self.toggle_enhance)
        self.enhance_btn.setCheckable(True)
        self.enhance_btn.setChecked(self.prefs['enhance'])
        self.font_btn=button('排版','font','字体、字号、行距、主题  A',self.style_dialog)
        self.minus=button('','minus','缩小  Ctrl+−',lambda:self.zoom(-1))
        self.plus=button('','plus','放大  Ctrl++',lambda:self.zoom(1))
        self.find_btn=button('','search','搜索正文  Ctrl+F',self.find)
        self.bookmark_btn=button('','bookmark','添加或取消书签  Ctrl+D',self.mark)
        self.full=button('','maximize','全屏  F11',win.fullscreen)
        self.mini_btn=button(' 小窗','mini','纯净小窗  Tab / F8\n移到顶部或按 Esc 复原',self.immersive)
        self.mini_btn.setStyleSheet('QPushButton { color:#4f4236; font-weight:600; background:#f4f2ee; } QPushButton:hover {background:#e8e3db;}')
        self.more=button('','more','更多选项',self.more_menu)
        for w in (self.minus,self.plus,self.fit_btn,self.enhance_btn,self.font_btn,self.find_btn,
                  self.bookmark_btn,self.mini_btn,self.full,self.more):
            t.addWidget(w)
        self.findbar,h = row(45,(10,3,10,3),5,True)
        self.query=QLineEdit()
        self.query.setPlaceholderText('查找书中文字')
        self.query.returnPressed.connect(self.next_result)
        self.found=label('',12,False,MUTED)
        h.addWidget(self.query,1)
        h.addWidget(self.found)
        h.addWidget(button('下一个',fn=self.next_result))
        h.addWidget(button('','close','关闭查找',self.hide_find))
        self.findbar.hide()
        self.root.addWidget(self.findbar)
        self.area=QStackedLayout()
        self.root.addLayout(self.area,1)
        self.txt=TextView(self.prefs)
        self.area.addWidget(self.txt)
        self.txt.turn.connect(self.step)
        self.txt.zoom.connect(lambda i:self.zoom(-i))
        self.txt.changed.connect(self.status)
        self.page=None
        if not self.text:
            self.page=PageView(book,self.record,self.prefs)
            self.page.turn.connect(self.step)
            self.page.toggleFit.connect(self.toggle_fit)
            self.page.changed.connect(self.status)
            self.area.addWidget(self.page)
            self.area.setCurrentWidget(self.page)
        self.bottom,l=row(36,(8,0,8,0),4)
        self.bottom.setStyleSheet('QFrame {background:#ffffff;}')
        self.root.addWidget(self.bottom)
        self.prev=button('','left','上一页',lambda:self.step(-1),height=30)
        self.next=button('','right','下一页',lambda:self.step(1),height=30)
        self.posbtn=button(' ','','跳转到章节或页码  Ctrl+G',self.goto,height=30)
        self.posbtn.setStyleSheet('font:13px "Consolas","Microsoft YaHei UI";color:#645749;padding:0 4px;')
        self.progress=QSlider(Qt.Horizontal)
        self.progress.setCursor(Qt.PointingHandCursor)
        self.progress.setFocusPolicy(Qt.NoFocus)
        self.progress.setRange(0,book.count-1)
        self.progress.sliderReleased.connect(lambda:self.go(self.progress.sliderPosition()))
        self.progress.actionTriggered.connect(self.track)
        self.progress.setPageStep(1)
        self.progress.sliderMoved.connect(self.preview_pos)
        self.percent=label('',12,False,'#645749')
        self.percent.setStyleSheet('font:13px "Consolas";color:#645749;')
        self.progress.setStyleSheet('QSlider::groove:horizontal {height:2px;background:#e3dfda;} QSlider::sub-page:horizontal {background:#998879;} QSlider::handle:horizontal {background:#625141;width:10px;height:10px;border-radius:5px;margin:-4px 0;}')
        for w in (self.prev,self.posbtn,self.progress,self.percent,self.next):
            l.addWidget(w,1 if w==self.progress else 0)
        self.init_shortcuts()
        self.controls()

    def init_shortcuts(self):
        shortcut(self,'Ctrl+Shift+M',self.win.mini.edit_style)
        for k,fn in (('Space',lambda:self.step(1)),('PgDown',lambda:self.step(1)),('PgUp',lambda:self.step(-1)),
             ('Right',lambda:self.horizontal(1)),('Left',lambda:self.horizontal(-1)),
             ('Up',lambda:self.step(-1)),('Down',lambda:self.step(1)),
             ('Ctrl+Left',lambda:self.go(self.index-1)),('Ctrl+Right',lambda:self.go(self.index+1)),
             ('Home',lambda:self.go(0)),('End',lambda:self.go(self.book.count-1,-1)),
             ('Ctrl+=',lambda:self.zoom(1)),('Ctrl++',lambda:self.zoom(1)),('Ctrl+-',lambda:self.zoom(-1)),
             ('Ctrl+F',self.find),('Ctrl+L',self.directory),('Ctrl+G',self.goto),('Ctrl+D',self.mark),
             ('A',self.style_dialog),('W',self.toggle_fit),('E',self.toggle_enhance),
             ('Ctrl+C',self.txt.copy),('F3',self.next_result)):
            shortcut(self,k,fn)

    @property
    def reading_text(self):
        return self.text or self.flow

    def activate(self):
        self.record['opened']=time.time()
        if not self.active:
            self.active=True
            self.go(self.index,self.record.get('offset',0),True)
            if self.record.get('flow') and self.book.kind=='pdf':
                self.reflow(restoring=True)
        else:
            if self.reading_text:
                self.txt.layout_text()
            else:
                self.page.render()
        self.controls()
        self.status()
        self.setFocus()

    def go(self, i, pos=0, restore=False):
        if i<0 or i>=self.book.count:
            return
        self.loading=True
        self.index=i
        if self.text:
            self.txt.load(self.book.parts[i],pos)
        elif self.flow:
            with PDF_LOCK:
                s=self.book.pdf[i].get_text('text',sort=True).strip()
            self.txt.load(s or '本页没有可提取的文字，请从右上角菜单切回原版。',pos)
        else:
            self.page.load(i,pos<0,restore)
        self.loading=False
        self.status()

    def reflow(self,restoring=False):
        if self.book.kind!='pdf':
            return
        if not self.flow:
            with PDF_LOCK:
                s=self.book.pdf[self.index].get_text('text').strip()
            if not s:
                QMessageBox.information(self,'文字重排','本页未找到可提取的文字。扫描件可使用「增强」、适宽或按住右键放大。')
                return
        self.flow=not self.flow
        self.record['flow']=self.flow
        self.area.setCurrentWidget(self.txt if self.flow else self.page)
        self.controls()
        self.go(self.index,self.record.get('flowpos',0) if restoring else 0)

    def controls(self):
        narrow=self.width()<580
        text=self.reading_text
        self.font_btn.setVisible(text)
        self.fit_btn.setVisible(not text)
        self.enhance_btn.setVisible(not text)
        self.enhance_btn.setChecked(self.prefs['enhance'])
        self.find_btn.setVisible(self.book.kind!='comic' and (text or not narrow))
        self.full.setVisible(not narrow)
        self.mini_btn.setText(' 小窗' if self.width()>=445 else '')
        self.minus.setVisible(self.width()>=650)
        self.plus.setVisible(self.width()>=650)
        self.back.setText('书架' if self.width()>=430 else '')
        self.bookmark_btn.setVisible(self.width()>=400)
        if self.page:
            wide = self.page.fit=='width'
            self.fit_btn.setIcon(icon('fit' if wide else 'wide'))
            self.fit_btn.setToolTip('整页显示  W' if wide else '适合宽度  W')
        self.title_text()

    def resizeEvent(self,e):
        self.controls()
        QTimer.singleShot(0,self.title_text)

    def title_text(self):
        name=self.book.titles[self.index] if self.text else self.record['title']
        self.title.setToolTip(name)
        self.title.setText(QFontMetrics(self.title.font()).elidedText(name,Qt.ElideRight,max(0,self.title.width()-5)))

    def mark_at(self):
        for i,m in enumerate(self.record.get('marks',[])):
            if m[0]==self.index and (not self.reading_text or self.txt.first_pos()<=m[1] and
                                      (self.txt.pg==self.txt.total-1 or m[1]<self._next_pos())):
                return i
        return -1

    def _next_pos(self):
        return self.txt.doc.documentLayout().hitTest(QPointF(0,(self.txt.pg+1)*self.txt.h+10),Qt.FuzzyHit)

    def status(self):
        if self.loading or not self.active:
            return
        r=self.record
        r['index']=self.index
        if self.reading_text:
            t=self.txt
            r['offset' if self.text else 'flowpos']=t.anchor
            if self.text:
                n=self.book.offsets
                progress=(n[self.index]+len(t.text)*(t.pg+1)/t.total)/max(1,n[-1])
            else:
                progress=(self.index+(t.pg+1)/t.total)/self.book.count
            s=f'{self.index+1} / {self.book.count}  ·  {t.pg+1}/{t.total} 页'
            extra=f'{progress:.1%}'
        else:
            v=self.page
            r.update(fit=v.fit, factor=v.factor, angle=v.angle,panx=v.dx/v.maxx if v.maxx else 0.5,
                     pany=v.dy/v.maxy if v.maxy else 0)
            progress=(self.index+1)/self.book.count
            s=f'{self.index+1} / {self.book.count} 页'
            extra=f'{getattr(v,"scale",1):.0%}'
            self.percent.setToolTip('当前显示比例')
        self.bookmark_btn.setIcon(icon('marked' if self.mark_at()>=0 else 'bookmark'))
        r['progress']=progress
        self.posbtn.setText(s)
        self.percent.setText(extra)
        self.progress.setValue(self.index)
        self.title_text()
        self.win.lib.defer()

    def track(self,action):
        if not self.progress.isSliderDown() and self.progress.sliderPosition()!=self.index:
            self.go(self.progress.sliderPosition())

    def preview_pos(self,i):
        self.posbtn.setText(f'{i+1} / {self.book.count}')
        if self.text:
            self.title.setText(self.book.titles[i])

    def horizontal(self,d):
        if not self.reading_text:
            self.go(self.index+d*(-1 if self.record.get('rtl') else 1))
        else:
            self.step(d)

    def step(self,d):
        if not self.area.currentWidget().step(d):
            self.go(self.index+d,-1 if d<0 else 0)

    def zoom(self,d):
        if self.reading_text:
            self.prefs['px']=clamp(self.prefs['px']+d,12,54)
            self.txt.layout_text()
        else:
            self.page.zoom(d)
            self.controls()

    def toggle_fit(self):
        if not self.reading_text:
            self.page.set_fit('page' if self.page.fit=='width' else 'width')
            self.controls()

    def toggle_enhance(self):
        if not self.reading_text:
            self.prefs['enhance']=not self.prefs['enhance']
            self.enhance_btn.setChecked(self.prefs['enhance'])
            self.page.render()

    def immersive(self):
        self.win.mini.toggle()

    def goto(self):
        n,ok=QInputDialog.getInt(self,'跳转','输入章节序号' if self.text else '输入页码',self.index+1,1,self.book.count)
        if ok:
            self.go(n-1)

    def mark(self):
        marks=self.record.setdefault('marks',[])
        i=self.mark_at()
        if i>=0:
            marks.pop(i)
        else:
            name=self.book.titles[self.index] if self.text else f'第 {self.index+1} 页'
            if self.reading_text:
                name+=f' · {self.txt.pg+1}/{self.txt.total}'
            marks.append([self.index,self.txt.first_pos() if self.reading_text else 0,name])
            marks.sort()
        self.status()

    def directory(self):
        d=QDialog(self)
        d.setWindowTitle('目录与书签')
        d.resize(clamp(self.width()-40,340,510),clamp(self.height()-36,330,640))
        l=QVBoxLayout(d)
        l.setContentsMargins(17,15,17,15)
        bar,h=row()
        a=button('目录')
        b=button('书签')
        query=QLineEdit()
        query.setPlaceholderText('筛选章节 / 页码')
        h.addWidget(a); h.addWidget(b); h.addWidget(query,1)
        l.addWidget(bar)
        box=QListWidget()
        l.addWidget(box)
        a.setCheckable(True); b.setCheckable(True)
        def populate(marks):
            a.setChecked(not marks); b.setChecked(marks)
            box.clear()
            if marks:
                it=self.record.get('marks',[])
            elif self.text:
                it=[(i,0,name) for i,name in enumerate(self.book.titles)]
            elif self.book.toc:
                it=[(i,0,name) for i,name in self.book.toc]
            else:
                it=[(i,0,f'第 {i+1} 页') for i in range(self.book.count)]
            focus=0
            for idx,(i,pos,name) in enumerate(it):
                item=QListWidgetItem(f'{i+1:>3}    {name}' if self.text or self.book.toc else name)
                item.setData(Qt.UserRole,(i,pos))
                box.addItem(item)
                if i<=self.index:
                    focus=idx
            if box.count():
                box.setCurrentRow(focus)
                box.scrollToItem(box.currentItem(),QListWidget.PositionAtCenter)
            else:
                box.addItem('还没有书签，按 Ctrl+D 添加')
            apply_filter()
        def apply_filter():
            q=query.text().strip().casefold()
            for i in range(box.count()):
                box.item(i).setHidden(q not in box.item(i).text().casefold())
        def select(item):
            coords=item.data(Qt.UserRole)
            if coords is not None:
                d.accept()
                self.go(*coords)
        a.clicked.connect(lambda:populate(False))
        b.clicked.connect(lambda:populate(True))
        query.textChanged.connect(apply_filter)
        box.itemClicked.connect(select)
        box.itemActivated.connect(select)
        populate(False)
        d.exec()

    def find(self):
        if self.book.kind=='comic':
            return
        self.findbar.show()
        self.query.setFocus()
        self.query.selectAll()

    def hide_find(self):
        self.findbar.hide()
        self.last_search=None
        self.txt.selection=None
        if self.page:
            self.page.mark=None
        self.area.currentWidget().update()
        self.setFocus()

    def next_result(self):
        q=self.query.text().strip()
        if not q or not self.findbar.isVisible():
            self.find()
            return
        start=self.index
        follow=bool(self.last_search and self.last_search[:2]==(q,start))
        offset=self.last_search[2] if follow else 0
        for step in range(self.book.count+1):
            i=(start+step)%self.book.count
            at=offset if not step else 0
            if self.reading_text:
                if self.text:
                    s=self.book.parts[i]
                else:
                    with PDF_LOCK:
                        s=self.book.pdf[i].get_text('text',sort=True).strip()
                k=s.casefold().find(q.casefold(),at)
                if k==-1:
                    continue
                if i!=self.index:
                    self.go(i)
                self.txt.highlight(utf16pos(s,k),utf16pos(s,k+len(q)))
                self.last_search=q,i,k+len(q)
            else:
                with PDF_LOCK:
                    hits=self.book.pdf[i].search_for(q)
                if at>=len(hits):
                    continue
                if self.page.angle:
                    self.page.angle=0
                    self.page.render()
                if i!=self.index:
                    self.go(i)
                r=self.page.mark=hits[at]
                v=self.page
                v.dx=r.x0*v.scale-v.width()*0.3
                v.dy=r.y0*v.scale-v.height()*0.4
                v.bound(); v.update()
                self.last_search=q,i,at+1
            self.found.setText(f'第 {i+1} '+('节' if self.text else '页'))
            self.query.setFocus()
            return
        self.found.setText('未找到')

    def style_dialog(self):
        if not self.reading_text:
            if self.book.kind=='pdf':
                self.reflow()
            if not self.reading_text:
                return
        d=QDialog(self)
        d.setWindowTitle('阅读排版')
        d.setFixedWidth(370)
        l=QVBoxLayout(d)
        l.setContentsMargins(22,17,22,16)
        l.setSpacing(12)
        prefs=self.prefs
        sample=label('春风又绿江南岸，\n明月何时照我还。')
        sample.setAlignment(Qt.AlignCenter)
        sample.setFixedHeight(78)
        sample.setWordWrap(True)
        l.addWidget(sample)
        f=QFormLayout()
        f.setVerticalSpacing(10)
        f.setHorizontalSpacing(18)
        l.addLayout(f)
        faces=QComboBox()
        common=['Noto Serif SC','宋体','楷体','仿宋','微软雅黑','黑体','华文中宋','华文楷体','Noto Sans SC','等线']
        names=QFontDatabase.families()
        faces.addItems([a for a in common if a in names]+[a for a in names if a not in common and not a.startswith('@')])
        faces.setCurrentText(prefs['family'])
        faces.setFixedWidth(232)
        f.addRow('字体',faces)
        bar,h=row()
        size=QSpinBox(); size.setRange(12,54); size.setSuffix(' px'); size.setValue(prefs['px'])
        bold=QCheckBox('加粗'); bold.setChecked(prefs['bold'])
        h.addWidget(size,1); h.addSpacing(15); h.addWidget(bold)
        f.addRow('字号',bar)
        line=QSpinBox(); line.setRange(125,240); line.setSuffix(' %'); line.setSingleStep(5); line.setValue(prefs['line'])
        margin=QSpinBox(); margin.setRange(2,18); margin.setSuffix(' %'); margin.setValue(prefs['margin'])
        f.addRow('行距',line); f.addRow('页边距',margin)
        gap=QSpinBox(); gap.setRange(0,36); gap.setSuffix(' px'); gap.setValue(prefs['gap'])
        f.addRow('段间距',gap)
        theme=QComboBox(); theme.addItems(['纯白','暖黄','护眼绿','夜间','自定义颜色']); theme.setCurrentIndex(prefs['paper'])
        bar,h=row()
        h.addWidget(theme,1)
        color_btn=button('选色…',style='outline',height=30)
        h.addWidget(color_btn)
        f.addRow('底色',bar)
        bar,h=row()
        image_btn=button('选择图片…',style='outline',height=30)
        clear_btn=button('移除图片',height=30)
        h.addWidget(image_btn,1)
        h.addWidget(clear_btn)
        f.addRow('背景图',bar)
        opacity=QSpinBox(); opacity.setRange(0,100); opacity.setSuffix(' %'); opacity.setValue(prefs['opacity'])
        opacity.setSingleStep(5)
        f.addRow('图片浓度',opacity)
        small=self.txt.mini_style
        if small:
            f.setRowVisible(margin,False)
            if small['background']!='跟随排版':
                for field in (theme.parentWidget(),image_btn.parentWidget(),opacity):
                    f.setRowVisible(field,False)
            def open_appearance():
                d.accept()
                QTimer.singleShot(0,self.win.mini.edit_style)
            f.addRow('小窗专用',button('边框、留白与背景…','palette',fn=open_appearance,style='outline'))
        def apply():
            prefs.update(family=faces.currentText(),px=size.value(),bold=bold.isChecked(),
                         line=line.value(),margin=margin.value(),paper=theme.currentIndex(),
                         gap=gap.value(),opacity=opacity.value())
            self.txt.layout_text()
            bg,fg=paper_colors(prefs)
            if small and small['background']!='跟随排版':
                bg,fg=small['base'],small['ink']
            has_image=bool(prefs['image'])
            clear_btn.setEnabled(has_image)
            opacity.setEnabled(has_image)
            image_btn.setText('更换图片…' if has_image else '选择图片…')
            image_btn.setToolTip(prefs['image'])
            color_btn.setStyleSheet(f'background:{prefs["color"]};color:{paper_colors(dict(prefs,paper=4))[1]};border:1px solid #c9c4bb;')
            sample.setStyleSheet(f'font-family:"{faces.currentText()}"; font-size:{min(prefs["px"],26)}px;'
                                 f'color:{fg};background:{bg};border-radius:7px;font-weight:{600 if prefs["bold"] else 400};')
        def choose_color():
            color=QColorDialog.getColor(QColor(prefs['color']),d,'选择阅读底色')
            if color.isValid():
                prefs['color']=color.name()
                theme.setCurrentIndex(4)
                apply()
        def choose_image():
            path,_=QFileDialog.getOpenFileName(d,'选择背景图',prefs['image'] or str(Path.home()/'Pictures'),
                                                '图片 (*.png *.jpg *.jpeg *.bmp *.webp)')
            if path:
                if paper_image(path).isNull():
                    QMessageBox.warning(d,'无法显示','请选择可读取的本地图片。')
                    return
                prefs['image']=path
                apply()
        def clear():
            prefs['image']=''
            apply()
        image_btn.clicked.connect(choose_image)
        clear_btn.clicked.connect(clear)
        color_btn.clicked.connect(choose_color)
        for sig in (faces.currentIndexChanged,size.valueChanged,line.valueChanged,margin.valueChanged,theme.currentIndexChanged,bold.toggled,gap.valueChanged,opacity.valueChanged):
            sig.connect(apply)
        def reset():
            faces.setCurrentText(DEFAULTS['family']); size.setValue(DEFAULTS['px'])
            bold.setChecked(False); line.setValue(DEFAULTS['line']); margin.setValue(DEFAULTS['margin']); theme.setCurrentIndex(0)
            gap.setValue(DEFAULTS['gap']); opacity.setValue(DEFAULTS['opacity'])
            prefs['color']=DEFAULTS['color']
            clear()
        bar,h=row()
        h.addWidget(button('恢复默认',fn=reset)); h.addStretch()
        h.addWidget(button('完成',fn=d.accept,style='primary'))
        l.addWidget(bar)
        apply()
        d.exec()

    def more_menu(self):
        m=QMenu(self)
        m.addAction('打开图书…\tCtrl+O',self.win.pick)
        m.addAction('目录与书签\tCtrl+L',self.directory)
        m.addAction('添加 / 取消书签\tCtrl+D',self.mark)
        m.addSeparator()
        if self.book.kind=='pdf':
            m.addAction('返回原版页面' if self.flow else '文字重排与字体…',self.reflow if self.flow else self.style_dialog)
        if self.book.encoding:
            sub=m.addMenu('文本编码  ·  '+self.book.encoding)
            for enc in ('自动','UTF-8','GB18030','Big5','UTF-16-LE','UTF-16-BE','Windows-1252'):
                a=sub.addAction(enc)
                a.setCheckable(True); a.setChecked(self.record.get('encoding','自动')==enc)
                a.triggered.connect(lambda checked=False,enc=enc:self.change_encoding(enc))
        if not self.reading_text:
            sub=m.addMenu('增强强度')
            for i, name in enumerate(('柔和','标准','强力')):
                a=sub.addAction(name)
                a.setCheckable(True)
                a.setChecked(self.prefs['enhance'] and self.prefs['strength']==i)
                a.triggered.connect(lambda checked=False,i=i:self.strength(i))
            m.addAction('顺时针旋转',self.rotate)
            a=m.addAction('从右向左翻页')
            a.setCheckable(True); a.setChecked(self.record.get('rtl',False))
            a.toggled.connect(self.rtl)
        m.addAction('放大\tCtrl++',lambda:self.zoom(1))
        m.addAction('缩小\tCtrl+−',lambda:self.zoom(-1))
        m.addSeparator()
        m.addAction('纯净小窗\tTab / F8',self.immersive)
        m.addAction('小窗外观…\tCtrl+Shift+M',self.win.mini.edit_style)
        m.addAction('切换全屏\tF11',self.win.fullscreen)
        m.addAction('操作说明',self.win.help)
        m.addAction('关闭本书\tCtrl+W',self.win.close_active)
        menu_at(m,self.more)

    def strength(self,i):
        self.prefs.update(enhance=True,strength=i)
        self.enhance_btn.setChecked(True)
        self.page.render()

    def rtl(self,enabled):
        self.record['rtl']=enabled
        self.win.lib.defer()

    def rotate(self):
        self.page.angle=(self.page.angle+90)%360
        self.page.render()

    def change_encoding(self,encoding):
        try:
            book=open_book(self.path,encoding)
        except Exception as e:
            QMessageBox.warning(self,'无法切换编码',str(e))
            return
        self.book.close()
        self.book=book
        self.record['encoding']=encoding
        self.progress.setRange(0,book.count-1)
        self.go(min(self.index,book.count-1))
