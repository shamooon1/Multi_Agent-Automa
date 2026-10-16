import zipfile
import xml.etree.ElementTree as ET

def get_docx_text(path):
    document = zipfile.ZipFile(path)
    xml_content = document.read('word/document.xml')
    document.close()
    tree = ET.XML(xml_content)
    
    namespace = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    text = []
    for paragraph in tree.iterfind('.//w:p', namespace):
        texts = [node.text for node in paragraph.iterfind('.//w:t', namespace) if node.text]
        if texts:
            text.append(''.join(texts))
    return '\n'.join(text)

with open('temp_srs.txt', 'w', encoding='utf-8') as f:
    f.write(get_docx_text('Automa_Shamoon_Israr SRS Doc.docx'))
