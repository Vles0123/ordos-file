"""Build tiny, deterministic office fixtures for the desktop acceptance test."""
import csv
import io
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(sys.argv[1])
ROOT.mkdir(parents=True,exist_ok=True)
FOLLOW = ROOT / '跟进记录'
FOLLOW.mkdir(exist_ok=True)

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
FONT = '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:eastAsia="Microsoft YaHei" />'

def p(text, size=23, color='38415C', bold=False, before=0, after=110, align='left', line=370, border=False):
    rule = '<w:pBdr><w:bottom w:val="single" w:sz="9" w:space="7" w:color="5758D9"/></w:pBdr>' if border else ''
    props = f'{rule}<w:spacing w:before="{before}" w:after="{after}" w:line="{line}" w:lineRule="atLeast"/><w:jc w:val="{align}"/>'
    weight = '<w:b/><w:bCs/>' if bold else ''
    fmt = f'{FONT}{weight}<w:color w:val="{color}"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
    return f'<w:p><w:pPr>{props}</w:pPr><w:r><w:rPr>{fmt}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'

def table():
    widths = [1810,1800,2250,3390]
    rows = [
        ('交付批次','计划数量','预计含税金额','到货安排'),
        ('第一批','80 吨','84,000 元','待确认时间和卸货位'),
        ('第二批','90 吨','94,500 元','首批验收后排期'),
        ('第三批','90 吨','94,500 元','复核库存后排期'),
        ('合计','260 吨','273,000 元','以实际验收为准'),
    ]
    margins = ''.join(f'<w:{side} w:w="{width}" w:type="dxa"/>' for side,width in [('top',90),('left',140),('bottom',90),('right',140)])
    out = [f'<w:tbl><w:tblPr><w:tblW w:w="{sum(widths)}" w:type="dxa"/><w:tblLayout w:type="fixed"/><w:tblCellMar>{margins}</w:tblCellMar></w:tblPr>']
    out.append('<w:tblGrid>'+''.join(f'<w:gridCol w:w="{width}"/>' for width in widths)+'</w:tblGrid>')
    for i,values in enumerate(rows):
        out.append('<w:tr><w:trPr><w:cantSplit/></w:trPr>')
        final = i == len(rows)-1
        color = 'FFFFFF' if i==0 else '353786' if final else '303953'
        bg = '37396D' if i==0 else 'E7E9FF' if final else 'F3F5FB' if i%2 else 'FAFBFF'
        for j,value in enumerate(values):
            out.append(f'<w:tc><w:tcPr><w:tcW w:w="{widths[j]}" w:type="dxa"/><w:shd w:val="clear" w:color="auto" w:fill="{bg}"/><w:vAlign w:val="center"/></w:tcPr>')
            out.append(p(value,21,color,i==0 or final,after=0,line=320,align='right' if j in (1,2) else 'left'))
            out.append('</w:tc>')
        out.append('</w:tr>')
    out.append('</w:tbl>')
    return ''.join(out)

parts = [
 p('脉络   /   演示项目                                           交付计划     ·     内部草稿',20,'5758D9',True,after=450,border=True),
 p('青禾牧场冬储补库',44,'242453',True,after=80,line=630),
 p('天然羊草分批到货计划',29,'48528B',True,after=330,line=420),
 p('客户名  青禾牧场     /     达拉特旗 · 白泥井',22,'525F7C',after=70),
 p('交付时间  首批拟于周三上午到场，等待采购确认。',23,'242453',True,after=80),
 p('本版说明  本计划仅供排期，尚未发货，也未签收。',22,'525F7C',after=300),
 p('计划数量与金额',27,'242453',True,after=135,line=400),
 p('本次补库共 260 吨，按含税单价 1,050 元 / 吨测算，拟分三批交付。',22,after=185),
 table(),
 p('发车前核对',27,'242453',True,before=380,after=125,line=400),
 p('01    每周二联系采购对接人周平，确认本周到货量、卸货位和时间。',22),
 p('02    收到确认后再安排车辆，随车附上相应批次的装车净重和质检记录。',22),
 p('03    按实际验收数量核对结算明细，再和财务确认分期开票安排。',22,after=280),
 p('演示专用   ·   所有资料均为虚构，不能据此发货或结算。',19,'697590',before=150),
 '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1250" w:right="1328" w:bottom="1250" w:left="1328" w:header="560" w:footer="560" w:gutter="0"/></w:sectPr>',
]
body = ''.join(parts)
xml = {
 '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
 '_rels/.rels': f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{REL}/officeDocument" Target="word/document.xml"/></Relationships>',
 'word/document.xml': f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>',
}
with zipfile.ZipFile(ROOT / '青禾牧场到货计划.docx','x') as archive:
    for key,value in xml.items():
        item = zipfile.ZipInfo(key,(2026,12,15,12,0,0))
        archive.writestr(item,HEAD+value,compress_type=zipfile.ZIP_DEFLATED)
stream = io.StringIO()
csv.writer(stream).writerows([
    ('资料用途','交付批次','拟交付数量（吨）','含税单价（元/吨）','预计含税金额（元）','状态'),
    ('虚构演示','第一批',80,1050,84000,'待确认'),
    ('虚构演示','第二批',90,1050,94500,'待排期'),
    ('虚构演示','第三批',90,1050,94500,'待排期'),
    ('虚构演示','合计',260,'',273000,'以实际验收为准'),
])
(ROOT / '分批清单.csv').write_bytes(stream.getvalue().encode('utf-8-sig'))
(FOLLOW / '周二回访.txt').write_text("""青禾牧场冬储补库
演示专用，以下均为虚构事项。

客户希望每周二确认本周到货计划。采购对接人为周平。

下次跟进
请确认首批 80 吨的到货时间和卸货位。项目有三批，合计 260 吨。
确认后再安排发车，并将质检记录和装车净重一并留档。
财务需要按批次核对验收数量，客户接受分期开票。
""",encoding='utf-8')
