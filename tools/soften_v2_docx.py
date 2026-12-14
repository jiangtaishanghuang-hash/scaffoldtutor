from docx import Document
p='submission_v2/01_作品信息收集表_ScaffoldTutor_v2.docx'
d=Document(p)

def set_cell(cell,text):
    par=cell.paragraphs[0]
    runs=par.runs
    if runs:
        font=runs[0].font
        for r in runs: r.text=''
        runs[0].text=text
        runs[0].font.name=font.name; runs[0].font.size=font.size; runs[0].font.bold=font.bold
    else:
        par.add_run(text)

tech=d.tables[0].rows[14].cells[1]
# dataset table D3 row
for t in tech.tables:
    for row in t.rows:
        texts=[c.text.strip() for c in row.cells]
        if any(x.startswith('D3') for x in texts) and len(row.cells)>=5:
            vals=['D3 构造校准','同一批提交，AI 起草 + 规则偏移','24 份','仅用于回归定位，不作准确率','非教师独立双评']
            for c,v in zip(row.cells,vals): set_cell(c,v)
        elif any(x=='批改差异' for x in texts) and len(row.cells)==4:
            vals=['批改差异（构造校准）','24 份构造校准；不作准确率','非教师独立双评','构造样例']
            for c,v in zip(row.cells,vals): set_cell(c,v)
# caveat wording
for t in d.tables:
    for row in t.rows:
        for c in row.cells:
            for par in c.paragraphs:
                if '50.0%' in par.text:
                    for r in par.runs:
                        if '50.0%' in r.text: r.text=r.text.replace('50.0%','批改差异')
d.save(p)
print('softened')
