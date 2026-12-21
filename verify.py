"""Run from the project directory. All writes stay in a disposable test profile."""
import tempfile
import sys
import os
import traceback
import zipfile
import io
import re
from pathlib import Path
from PIL import Image,ImageChops,ImageStat,ImageDraw
import pymupdf

sandbox=tempfile.TemporaryDirectory(prefix='room305_verify_')
base=Path(sandbox.name)
os.environ['ROOM305_HOME']=str(base/'home')
from main import setup,Window
from books import decode,open_book,resize_page,thumbnail
from library import ORIGINAL
from frames import PRESETS
from mini_style import StyleDialog
from unittest.mock import patch
from PySide6.QtTest import QTest
from PySide6.QtGui import QCursor,QImage
from PySide6.QtWidgets import QApplication,QComboBox,QSpinBox,QListWidget,QDialog
from PySide6.QtCore import QTimer, Qt, QPointF, QPoint
errors=[]
def on_error(*exc):
    errors.append(exc[1])
    traceback.print_exception(*exc)
sys.excepthook=on_error
app=setup()
app.setQuitOnLastWindowClosed(False)

def wait(ms=50):
    QTest.qWait(ms)
    app.processEvents()

def check(name,ok):
    if errors:
        raise RuntimeError(errors)
    if not ok:
        raise AssertionError(name)
    print('PASS',name,flush=True)

def key(key,modifier=Qt.NoModifier):
    target=app.focusWidget() or app.activeWindow()
    QTest.keyClick(target,key,modifier)
    wait()

def close_dialog(fn):
    def handle():
        d=app.activeModalWidget()
        try:
            fn(d)
        finally:
            if d:
                d.accept()
    QTimer.singleShot(80, handle)

def detail(im):
    x=im.convert('L')
    return ImageStat.Stat(ImageChops.difference(x,ImageChops.offset(x,1,0)).crop((1,1,x.width-1,x.height-1))).mean[0]

def run():
    txt=base/'排版与进度.txt'
    example='第一章 林间\n'+('　　这是一段用于检查翻页位置、汉字显示和字体的内容。\n'*200)+'第二章 海边\n'+('　　远处有海鸥，潮水正在退去。\n'*110)
    txt.write_bytes(example.encode('gb18030'))
    check('GB18030, UTF-8 BOM, UTF-16',all(decode(example.encode(enc))[0]==example for enc in ['gb18030','utf-8-sig','utf-16']))
    cbz=base/'图集.cbz'
    with zipfile.ZipFile(cbz,'w') as z:
        for i in [10,2,1]:
            im=Image.new('RGB',(1000,1600),'white')
            p=ImageDraw.Draw(im)
            for j in range(0,1200,30):
                p.line((0,j,1000,j+350),fill='black',width=3)
            p.text((450,720),str(i),fill='red',font_size=180)
            out=io.BytesIO(); im.save(out,'PNG')
            z.writestr(f'p{i}.png',out.getvalue())
    pdf=base/'原版与重排.pdf'
    with pymupdf.open() as b:
        for i in range(3):
            page=b.new_page()
            page.insert_text((20,100),f'Example {i}',fontsize=28)
        b.save(pdf)
    w=Window()
    w.resize(480,423)
    w.show();w.activateWindow();wait(180)
    recents=[Path(p) for p in w.lib.books]
    if ORIGINAL.is_file() and recents:
        check('recent books indexed',all(p.is_file() for p in recents))
        print('Recent books',len(recents))
    w.open(txt);wait()
    v=w.current
    check('TXT decoding, chapters, pages',v.book.count==2 and v.book.encoding=='GB18030' and v.txt.total>5)
    key(Qt.Key_Right)
    check('right key',v.txt.pg==1)
    v.go(0)
    initial=v.txt.total
    anchors=[]
    for i in range(initial):
        v.txt.jump(i)
        anchors.append(v.txt.anchor)
        v.txt.locate(v.txt.anchor)
        assert v.txt.pg==i,(i,v.txt.pg)
    check('all text page boundaries',all(a<b for a,b in zip(anchors,anchors[1:])))
    v.txt.jump(6)
    old=v.txt.anchor
    normal=w.geometry()
    cursor=QCursor.pos()
    try:
        v.mini_btn.click();wait(130)
        check('frameless mini only', bool(w.windowFlags() & Qt.FramelessWindowHint) and not v.top.isVisible() and
              not v.bottom.isVisible() and v.txt.size()==w.size() and not w.tabs.isVisible())
        QCursor.setPos(w.mapToGlobal(QPoint(125,8)));wait(220)
        if not w.mini.bar.isVisible():
            print('hover test pointer',w.mapFromGlobal(QCursor.pos()),'window',w.geometry(),'buttons',app.mouseButtons(),'timer',w.mini.watch.isActive())
        check('top hover', w.mini.bar.isVisible() and w.mini.restore.isVisible())
        check('gold border and round window mask', w.mini.style_data==PRESETS['白纸细金'] and
              w.mini.border.isVisible() and not w.mask().contains(QPoint(0,0)) and w.mask().contains(QPoint(42,1)))
        def test_styles(d):
            check('palette opens editor',isinstance(d,StyleDialog))
            d.spins['radius'].setValue(35)
            d.spins['weight'].setValue(2.5)
            d.spins['alpha'].setValue(81)
            check('live frame controls',w.mini.style_data['radius']==35 and w.mini.style_data['weight']==2.5 and abs(w.windowOpacity()-.81)<.01)
            d.load(PRESETS['暮色浅金'])
            check('gradient on page',v.txt.grab().toImage().pixelColor(25,5).name()!='#ffffff')
            d.load(PRESETS['素白无框'])
            check('square corners without line',w.mask().isEmpty())
            d.reject()
        def show_test():
            d=app.activeModalWidget()
            try:
                test_styles(d)
            finally:
                if d and d.isVisible():
                    d.reject()
        QTimer.singleShot(100,show_test)
        w.mini.customize.click();wait()
        check('cancel rolls back',w.mini.style_data==PRESETS['白纸细金'] and w.windowOpacity()==1 and not w.mask().isEmpty())
        close_dialog(lambda d:check('font controls remain accessible in mini',bool(d.findChildren(QSpinBox))))
        v.style_dialog();wait()
        def save_style(d):
            d.load(PRESETS['松绿双线'])
            d.spins['radius'].setValue(21)
            with patch('mini_style.QInputDialog.getText',return_value=('我的测试搭配',True)):
                d.save_as()
        close_dialog(save_style)
        w.mini.edit_style()
        check('custom preset saved',w.lib.data['mini_presets']['我的测试搭配']['radius']==21)
        QCursor.setPos(w.mapToGlobal(QPoint(115,138)));wait(480)
        check('controls hide on leave', not w.mini.bar.isVisible())
        QCursor.setPos(w.mapToGlobal(QPoint(125,8)));wait(180)
        w.mini.pin.click();wait(100)
        check('optional always-on-top', bool(w.windowFlags() & Qt.WindowStaysOnTopHint))
        w.resize(300,183);wait()
        QTest.mouseClick(w.mini.restore,Qt.LeftButton);wait(130)
        check('restore controls and geometry',v.top.isVisible() and v.bottom.isVisible() and w.mask().isEmpty() and
              not w.mini.border.isVisible() and v.txt.mini_style is None and
              not w.windowFlags() & (Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint) and
              w.geometry()==normal and v.txt.anchor==old)
        key(Qt.Key_Tab);wait()
        check('remember mini size',w.mini.view is v and abs(w.width()-300)<2)
        w.resize(normal.size())
        key(Qt.Key_Escape)
        check('escape restore',w.mini.view is None and v.top.isVisible())
        key(Qt.Key_F8)
        check('F8 enter',w.mini.view is v)
        key(Qt.Key_Tab)
        check('Tab restore',v.top.isVisible() and w.mini.view is None)
    finally:
        QCursor.setPos(cursor)
    check('pure white default',v.txt.grab().toImage().pixelColor(1,1).name()=='#ffffff')
    v.prefs.update(paper=4,color='#384854')
    check('custom solid background',v.txt.grab().toImage().pixelColor(1,1).name()=='#384854')
    pic=base/'自选背景.png'
    Image.new('RGB',(100,60),'#acdeff').save(pic)
    v.prefs.update(image=str(pic),opacity=100)
    check('local wallpaper',v.txt.grab().toImage().pixelColor(1,1).name()=='#acdeff')
    v.prefs.update(image='',paper=0,opacity=18)
    def change(d):
        assert isinstance(d,QDialog)
        d.findChildren(QComboBox)[0].setCurrentText('楷体')
        d.findChildren(QSpinBox)[0].setValue(27)
    close_dialog(change)
    v.font_btn.click()
    wait()
    check('font, size, repagination, anchor',v.txt.doc.defaultFont().family()=='楷体' and v.txt.doc.defaultFont().pixelSize()==27 and v.txt.total!=initial and v.txt.anchor==old)
    v.mark()
    check('bookmark stored',v.mark_at()==0)
    close_dialog(lambda d:check('TOC data',d.findChild(QListWidget).count()==2))
    v.directory()
    v.find();v.query.setText('海鸥');v.next_result();wait()
    check('find across chapters',v.index==1 and v.txt.selection)
    check('selection',v.txt.selection[1]-v.txt.selection[0]==2)
    v.hide_find();wait()
    v.txt.jump(4);wait()
    pos=v.txt.anchor
    w.home();wait()
    w.shelf.search.setText('排版与进度');wait()
    check('shelf search',w.shelf.grid.count()==1)
    w.shelf.search.clear()
    w.close();wait()
    w=Window()
    w.show();w.activateWindow();wait()
    w.open(txt);wait(160);v=w.current
    check('restart restores named theme',w.mini.style_data==w.lib.data['mini_presets']['我的测试搭配'] and w.mini.style_data['radius']==21)
    check('restart restores location, prefs, bookmarks', v.index==1 and v.txt.anchor==pos and v.txt.pg==4 and v.prefs['family']=='楷体' and len(v.record['marks'])==1)
    w.lib.add([cbz,pdf])
    v.immersive();w.resize(355,395);wait(150)
    m=w.mini
    m.watch.stop()
    m.bar.hide()
    m.pin.click();wait()
    m.apply_style(dict(PRESETS['白纸细金'],padx=15,pady=15))
    geometry=w.geometry()
    saved_style=dict(m.style_data)
    popup=m.switcher
    def mini_ok():
        return (w.current is m.view and w.geometry()==geometry and not w.tabs.isVisible()
                and not w.current.top.isVisible() and not w.current.bottom.isVisible()
                and w.windowFlags() & Qt.FramelessWindowHint and w.windowFlags() & Qt.WindowStaysOnTopHint
                and m.style_data==saved_style and m.border.isVisible() and popup.isHidden())
    v.prefs['family']='仿宋_GB2312'
    v.txt.layout_text()
    for padding in [15,23,37]:
        m.apply_style(dict(saved_style,padx=padding,pady=padding))
        metrics=v.txt.grab().toImage().convertToFormat(QImage.Format_RGBA8888)
        img=Image.frombytes('RGBA',(metrics.width(),metrics.height()),bytes(metrics.constBits())).convert('L')
        l,t,r,b=ImageChops.invert(img).getbbox()
        check(f'balanced ink margins {padding}',abs(l+r-img.width)<=3 and abs(t+b-img.height)<=3)
    v.prefs['family']='楷体'
    m.apply_style(saved_style)
    m.books.click();wait()
    check('mini switcher opens',popup.isVisible() and popup.search.hasFocus())
    popup.search.setText('不存在的测试书名')
    check('no search match',popup.empty.isVisible() and not popup.list.count())
    key(Qt.Key_Escape)
    check('dismiss stays in mini',mini_ok())
    key(Qt.Key_B,Qt.ControlModifier)
    popup.search.setText('图集.cbz');wait()
    check('filtered shelf',popup.isVisible() and popup.list.count()==1)
    key(Qt.Key_Return);wait(150)
    check('switch from novel to comic',mini_ok() and w.current.book.path==cbz)
    w.current.go(2)
    m.books.click();wait()
    check('recent book promoted',popup.list.item(0).data(Qt.UserRole)==str(txt))
    hit=popup.list.visualItemRect(popup.list.item(0)).center()
    QTest.mouseClick(popup.list.viewport(),Qt.LeftButton,Qt.NoModifier,hit);wait()
    check('click restores novel progress',mini_ok() and w.current is v and v.txt.anchor==pos and v.index==1)
    key(Qt.Key_Tab,Qt.ControlModifier);wait(140)
    check('Ctrl+Tab restores comic page',mini_ok() and w.current.book.path==cbz and w.current.index==2)
    with patch('main.QFileDialog.getOpenFileNames',return_value=([str(pdf)],'')):
        key(Qt.Key_O,Qt.ControlModifier)
    wait(140)
    check('Ctrl+O in place',mini_ok() and w.current.book.path==pdf)
    w.close_active();wait()
    check('close one tab in mini',mini_ok())
    w.close_active();wait()
    check('back to novel in mini',mini_ok() and w.current is v)
    v.immersive();wait()
    check('normal controls after several switches',v.top.isVisible() and not w.mini.view and w.size()==normal.size())
    w.lib.books[str(cbz)].pop('index',None)
    w.close_active();wait()
    w.open(cbz);wait(140)
    v=w.current
    check('natural comic page order',v.book.pages==['p1.png','p2.png','p10.png'])
    check('high DPI',abs(v.page.frame.height()-v.page.devicePixelRatioF()*v.page.height())<=1)
    v.enhance_btn.click();wait()
    check('enhancement toggle',not v.prefs['enhance'])
    v.strength(0); soft=v.page.frame.copy()
    v.strength(2); strong=v.page.frame.copy()
    v.strength(1)
    check('three enhancement levels',v.prefs['enhance'] and strong!=soft and v.page.frame!=soft and v.page.frame!=strong)
    v.fit_btn.click();wait(120)
    check('fit width',v.page.maxy>50 and abs(v.page.sx-480)<2)
    v.step(1)
    check('fit width panning',v.page.dy>0)
    v.page.magnify(QPointF(215,133))
    check('magnifier',v.page.lens and v.page.lens[1].width()>230)
    v.horizontal(1);wait()
    check('comic page turns',v.index==1)
    v.immersive();wait(130)
    check('compact',v.page.height()==w.height())
    v.immersive();wait(150)
    w.open(pdf);wait(160)
    v=w.current
    check('PDF render',v.book.count==3 and v.page.frame and not v.page.error)
    v.find();v.query.setText('Example 2');v.next_result()
    check('PDF search',v.index==2 and v.page.mark)
    v.hide_find();v.reflow()
    check('PDF reflow',v.flow and 'Example 2' in v.txt.text)
    v.reflow()
    check('PDF restore original',not v.flow and v.page.frame)
    v.immersive();wait()
    w.next_tab();wait()
    check('switch tabs from mini',w.current.book.path==cbz and w.mini.view is w.current and not w.tabs.isVisible())
    w.next_tab();wait()
    w.mini.leave();wait()
    check('return to previous tab with toolbar',w.current is v and v.top.isVisible())
    w.next_tab();wait()
    w.close_active();w.close_active();wait()
    check('close tabs',not w.current)
    w.open(txt);wait()
    w.current.immersive();wait()
    w.resize(303,186);wait()
    w.mini.close.click();wait()
    check('floating close',not w.isVisible())
    w=Window(); w.show();wait()
    w.open(txt);wait()
    check('normal after closing mini',w.current.top.isVisible() and w.size()==normal.size() and not w.mini.view)
    w.close();wait()
    import gc
    gc.collect()
    for path in recents:
        b=open_book(path)
        assert b.count>0
        if b.kind=='comic' and path.suffix=='.epub':
            im=b.image(min(10,b.count-1))
            ww=int(im.width*510/im.height)
            plain=resize_page(im,(ww,510),False)
            enhanced=resize_page(im,(ww,510),True)
            score1,score2=detail(plain),detail(enhanced)
            print('EPUB',b.count,im.size,'->',enhanced.size,'adjacent pixel contrast',round(score1,2),'->',round(score2,2))
            check('enhanced edge contrast',score2>score1)
        b.close()
        assert thumbnail(path) is not None
    check('read recent titles + thumbnails',not errors)
    print('ALL CHECKS PASSED')

if __name__=='__main__':
    try:
        run()
    except BaseException:
        traceback.print_exc()
        sys.exit(1)
