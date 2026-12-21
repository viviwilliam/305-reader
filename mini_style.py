"""Live appearance editor for the borderless reading window."""
from pathlib import Path
from PySide6.QtCore import Qt, QRectF, QPoint, QPointF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QBrush, QIcon, QPixmap, QFontMetricsF
from PySide6.QtWidgets import (QDialog,QFormLayout,QVBoxLayout,QHBoxLayout,QWidget,
                              QStackedWidget,QComboBox,QDoubleSpinBox,QSlider,QColorDialog,
                              QFileDialog,QMessageBox,QInputDialog,QLabel)
from appearance import label,button,row,font,MUTED
from frames import GOLD,PRESETS,draw_border
from views import Paper,paper_image,paper_colors


class Preview(QWidget):
    def __init__(self,prefs):
        super().__init__()
        self.prefs=prefs
        self.paper=Paper()
        self.values=GOLD
        self.guide=None
        self.setFixedHeight(126)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#eeece8'))
        p.drawRoundedRect(QRectF(self.rect()),9,9)
        box=QRectF(self.rect()).adjusted(13,10,-13,-10)
        s=self.values
        mask=QPainterPath()
        mask.addRoundedRect(box,s['radius'],s['radius'])
        p.save()
        p.setOpacity(s['alpha']/100)
        p.setClipPath(mask)
        ink=self.paper.paint(p,box,self.prefs,s)
        p.setPen(QColor(ink))
        p.setFont(font(18,600 if self.prefs['bold'] else 400,self.prefs['family']))
        if self.guide:
            shade=QColor(177,149,94,46)
            if self.guide=='padx':
                for x in (box.left(),box.right()-s['padx']):
                    p.fillRect(QRectF(x,box.top(),s['padx'],box.height()),shade)
            else:
                for y in (box.top(),box.bottom()-s['pady']):
                    p.fillRect(QRectF(box.left(),y,box.width(),s['pady']),shade)
        lines=['山随平野尽，江入大荒流。','月下飞天镜，云生结海楼。']
        metrics=QFontMetricsF(p.font())
        bounds=metrics.tightBoundingRect(lines[0]).united(metrics.tightBoundingRect(lines[1]).translated(0,32))
        pos=box.center()-bounds.center()
        for i,text in enumerate(lines):
            p.drawText(pos+QPointF(0,i*32),text)
        p.setClipping(False)
        draw_border(p,box,s)
        p.restore()
        p.end()


class StyleDialog(QDialog):
    def __init__(self,mini):
        super().__init__(mini.win)
        self.mini=mini
        self.prefs=mini.win.lib.prefs
        self.values=dict(mini.style_data)
        self.start=dict(self.values)
        self.saved=dict(mini.win.lib.data.get('mini_presets',{}))
        self.busy=True
        self.setWindowTitle('小窗外观')
        self.setFixedWidth(442)
        body=QVBoxLayout(self)
        body.setContentsMargins(20,17,20,16)
        body.setSpacing(12)
        bar,h=row()
        self.presets=QComboBox()
        self.presets.setMinimumHeight(33)
        self.presets.activated.connect(self.choose_preset)
        h.addWidget(self.presets,1)
        h.addWidget(button('另存为…',fn=self.save_as,style='outline'))
        self.delete=button('删除',fn=self.remove_preset)
        h.addWidget(self.delete)
        body.addWidget(bar)
        self.preview=Preview(self.prefs)
        body.addWidget(self.preview)
        bar,h=row()
        self.tabs=[]
        for index,title in enumerate(('边框与留白','背景与文字')):
            b=button(title,fn=lambda i=index:self.tab(i),height=32)
            b.setCheckable(True)
            self.tabs.append(b)
            h.addWidget(b,1)
        body.addWidget(bar)
        self.pages=QStackedWidget()
        body.addWidget(self.pages)
        self.spins={}
        self.colors={}
        self.sliders={}
        self.lines=QComboBox()
        self.lines.addItems(['实线','双线','虚线','点线','无边框'])
        self.lines.currentTextChanged.connect(lambda s:self.update_one('line',s))
        f=self.form()
        bar,h=row(gap=8)
        h.addWidget(self.lines,1)
        h.addWidget(self.color_button('stroke','边框颜色'),1)
        f.addRow('线条',bar)
        self.number(f,'粗细','weight',.5,6,.5)
        self.number(f,'圆角','radius',0,40)
        self.number(f,'左右留白','padx',6,64)
        self.number(f,'上下留白','pady',5,48)
        for field in ('padx','pady'):
            self.sliders[field].sliderPressed.connect(lambda field=field:self.show_margin(field))
            self.sliders[field].sliderReleased.connect(lambda:self.show_margin(None))
        self.number(f,'窗口不透明度','alpha',55,100,unit='%')
        f=self.form()
        self.background=QComboBox()
        self.background.addItems(['跟随排版','纯色','渐变','图片'])
        self.background.currentTextChanged.connect(lambda s:self.update_one('background',s))
        f.addRow('背景类型',self.background)
        bar,h=row(gap=8)
        h.addWidget(self.color_button('base','底色'),1)
        h.addWidget(self.color_button('end','渐变终点'),1)
        f.addRow('底色 / 渐变',bar)
        bar,h=row(gap=8)
        h.addWidget(self.color_button('ink','文字颜色'),1)
        self.auto=button('自动配色',fn=self.auto_ink,style='outline',height=31)
        h.addWidget(self.auto,1)
        f.addRow('文字颜色',bar)
        self.photo=button('选择图片…',fn=self.choose_photo,style='outline',height=31)
        f.addRow('背景图片',self.photo)
        self.number(f,'图片浓度','tint',0,100,unit='%')
        self.hint=label('',12,False,MUTED)
        self.hint.setWordWrap(True)
        self.hint.setFixedHeight(38)
        f.addRow(self.hint)
        bar,h=row()
        h.addWidget(button('恢复细金线',fn=self.reset))
        h.addStretch()
        h.addWidget(button('取消',fn=self.reject))
        h.addWidget(button('应用',fn=self.accept,style='primary'))
        body.addWidget(bar)
        self.refill()
        self.tab(0)
        self.load(self.values)
        self.adjustSize()

    def show_margin(self,field):
        self.preview.guide=field
        self.preview.update()

    def form(self):
        page=QWidget()
        f=QFormLayout(page)
        f.setContentsMargins(0,2,0,0)
        f.setHorizontalSpacing(16)
        f.setVerticalSpacing(8)
        f.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.pages.addWidget(page)
        return f

    def tab(self,i):
        for j,b in enumerate(self.tabs):
            b.setChecked(j==i)
        self.pages.setCurrentIndex(i)

    def number(self,form,title,k,lo,hi,step=1,unit='px'):
        slider=QSlider(Qt.Horizontal)
        slider.setRange(round(lo/step),round(hi/step))
        spin=QDoubleSpinBox()
        spin.setDecimals(int(step!=1))
        spin.setSingleStep(step)
        spin.setRange(lo,hi)
        spin.setSuffix(' '+unit)
        spin.setFixedWidth(95)
        spin.setKeyboardTracking(False)
        slider.valueChanged.connect(lambda val:spin.setValue(val*step))
        def edited(val):
            slider.setValue(round(val/step))
            self.update_one(k,val if step!=1 else round(val))
        spin.valueChanged.connect(edited)
        self.spins[k]=spin
        self.sliders[k]=slider
        bar,h=row(32,gap=12)
        h.addWidget(slider,1)
        h.addWidget(spin)
        form.addRow(title,bar)

    def color_button(self,k,title):
        b=button('颜色',fn=lambda:self.choose_color(k,title),style='outline',height=31)
        b.setToolTip(title+' · 可输入十六进制色值')
        self.colors[k]=b
        return b

    def choose_color(self,k,title):
        color=QColorDialog.getColor(QColor(self.values[k]),self,title,QColorDialog.DontUseNativeDialog)
        if color.isValid():
            if k in ('base','ink') and self.values['background']=='跟随排版':
                self.background.setCurrentText('纯色')
            self.update_one(k,color.name())

    def auto_ink(self):
        color=self.values['base']
        if self.values['background']=='渐变':
            a,b=QColor(color),QColor(self.values['end'])
            color=QColor.fromRgbF(*[(x+y)/2 for x,y in zip(a.getRgbF()[:3],b.getRgbF()[:3])]).name()
        self.update_one('ink',paper_colors({'paper':4,'color':color})[1])

    def choose_photo(self):
        path,_=QFileDialog.getOpenFileName(self,'选择小窗背景图',self.values['photo'] or str(Path.home()/'Pictures'),
                                           '图片 (*.png *.jpg *.jpeg *.bmp *.webp)')
        if not path:
            return
        if paper_image(path).isNull():
            QMessageBox.warning(self,'未能读取','请换一张可读取的本地图片。')
            return
        self.background.setCurrentText('图片')
        self.update_one('photo',path)

    def refill(self):
        self.presets.clear()
        self.presets.addItem('自定义搭配')
        self.presets.addItems(list(PRESETS)+list(self.saved))

    def choose_preset(self,i):
        if i:
            name=self.presets.itemText(i)
            self.load(PRESETS[name] if name in PRESETS else self.saved[name])
        else:
            self.refresh()

    def save_as(self):
        name,ok=QInputDialog.getText(self,'保存为我的搭配','搭配名称')
        name=name.strip()
        if not ok or not name:
            return
        if name in PRESETS or name=='自定义搭配':
            QMessageBox.information(self,'名称已使用','请为你的搭配换一个名称。')
            return
        if name in self.saved and QMessageBox.question(self,'更新搭配',f'覆盖「{name}」？',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        self.saved[name]=dict(self.values)
        self.refill()
        self.presets.setCurrentText(name)
        self.refresh()

    def remove_preset(self):
        name=self.presets.currentText()
        if name in self.saved and QMessageBox.question(self,'删除搭配',f'删除「{name}」？',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            del self.saved[name]
            self.refill()
            self.refresh()

    def reset(self):
        self.load(PRESETS['白纸细金'])

    def load(self,values):
        self.busy=True
        self.values={**GOLD,**values}
        self.lines.setCurrentText(self.values['line'])
        self.background.setCurrentText(self.values['background'])
        for k,spin in self.spins.items():
            spin.setValue(self.values[k])
            self.sliders[k].setValue(round(spin.value()/spin.singleStep()))
        self.busy=False
        self.refresh()

    def update_one(self,k,value):
        if self.busy:
            return
        self.values[k]=value
        self.refresh()

    def refresh(self):
        s=self.values
        if self.presets.currentText() not in self.saved or self.saved[self.presets.currentText()]!=s:
            all_styles={**self.saved,**PRESETS}
            self.presets.setCurrentText(next((name for name,cfg in all_styles.items() if cfg==s),'自定义搭配'))
        self.delete.setEnabled(self.presets.currentText() in self.saved)
        line=s['line']!='无边框'
        self.colors['stroke'].setEnabled(line)
        self.sliders['weight'].setEnabled(line)
        self.spins['weight'].setEnabled(line)
        mode=s['background']
        follow=mode=='跟随排版'
        self.colors['end'].setEnabled(mode=='渐变')
        self.auto.setEnabled(not follow)
        self.sliders['tint'].setEnabled(mode=='图片')
        self.spins['tint'].setEnabled(mode=='图片')
        path=s['photo']
        self.photo.setText('更换图片…' if path else '选择图片…')
        self.photo.setToolTip(path)
        tip='选择颜色会切换到独立底色。跟随排版时沿用 Aa 中的设置。' if follow else '小窗的颜色独立保存，普通阅读窗口保持原样。'
        if mode=='图片':
            tip='图片按窗口比例居中裁剪。' if path and Path(path).is_file() else '请选择本地图片。未找到图片时显示底色。'
        self.hint.setText(tip)
        bg,ink=paper_colors(self.prefs)
        for k,b in self.colors.items():
            value={'base':bg,'ink':ink}.get(k,s[k]) if follow else s[k]
            pix=QPixmap(18,18)
            pix.fill(QColor(value))
            p=QPainter(pix)
            p.setPen(QColor(80,74,62,65))
            p.drawRect(0,0,17,17)
            p.end()
            b.setIcon(QIcon(pix))
            b.setText(' '+value.upper())
        self.preview.values=dict(s)
        self.preview.update()
        self.mini.apply_style(s)

    def done(self,result):
        if result==QDialog.Accepted:
            lib=self.mini.win.lib
            lib.data['mini_style']=dict(self.values)
            lib.data['mini_presets']=dict(self.saved)
            lib.save()
        else:
            self.mini.apply_style(self.start)
        super().done(result)
