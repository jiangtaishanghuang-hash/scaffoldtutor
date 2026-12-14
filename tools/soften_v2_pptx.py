from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
path='submission_v2/02_作品介绍_ScaffoldTutor_v2.pptx'
prs=Presentation(path)
s10=prs.slides[9]
for sh in s10.shapes:
    if not sh.has_text_frame: continue
    t=sh.text.strip()
    if t=='12/24':
        for par in sh.text_frame.paragraphs:
            for r in par.runs: r.text=''
            par.runs[0].text='9'
    elif t=='批改命中 ≤10 分':
        for par in sh.text_frame.paragraphs:
            for r in par.runs: r.text=''
            par.runs[0].text='验收用例（acceptance/）'
    elif t.startswith('D1 坏计划 20 条'):
        for par in sh.text_frame.paragraphs:
            for r in par.runs: r.text=''
            par.runs[0].text='D1 坏计划 20 条 / 13 类错误码 → 20/20 拒绝\nD2 诱导提示 20 条 → 0/20 泄露\nD3 批改差异 24 份 → 构造校准，不作准确率\nD4 延迟 20 样本 → 882 / 1424ms，0/30 失败'
    elif t.startswith('边界：构造样本'):
        for par in sh.text_frame.paragraphs:
            for r in par.runs: r.text=''
            par.runs[0].text='边界：D1/D2 是回归清单，D3 是构造校准；不证明教学效果，不把 50.0% 当准确率。'

s4=prs.slides[3]
tb=s4.shapes.add_textbox(Inches(0.7),Inches(6.55),Inches(11.8),Inches(0.35))
tf=tb.text_frame; tf.word_wrap=True
para=tf.paragraphs[0]
r=para.add_run(); r.text='目标场景：高校项目制课程；二次函数是项目所需数学基础的最小验证样本，换课程只换白名单/任务包。'
r.font.name='微软雅黑'; r.font.size=Pt(10); r.font.bold=True; r.font.color.rgb=RGBColor(0x47,0x55,0x69)
prs.save(path)
print('saved')
