#!/usr/bin/env python3
"""
ERD PNG 이미지들과 HTML의 테이블 정보를 결합한 PDF 생성
각 다이어그램 이미지 다음에 해당 테이블들의 상세 정보 추가
"""
import struct
import zlib
from pathlib import Path
from html.parser import HTMLParser
import re

def read_png(png_path: Path) -> dict:
    """PNG 파일 읽기"""
    data = png_path.read_bytes()
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError(f"Not a PNG file: {png_path}")
    
    idx = 8
    chunks = {}
    
    while idx < len(data):
        length = struct.unpack('>I', data[idx:idx+4])[0]
        chunk_type = data[idx+4:idx+8].decode('latin-1')
        chunk_data = data[idx+8:idx+8+length]
        idx += 8 + length + 4  # +4 for CRC
        
        if chunk_type == 'IHDR':
            w, h = struct.unpack('>II', chunk_data[:8])
            bit_depth, color_type = struct.unpack('BB', chunk_data[8:10])
            chunks['IHDR'] = {'width': w, 'height': h, 'bit_depth': bit_depth, 'color_type': color_type}
        elif chunk_type == 'IDAT':
            chunks.setdefault('IDAT', b'')
            chunks['IDAT'] += chunk_data
        elif chunk_type == 'IEND':
            break
    
    return {'path': png_path, 'chunks': chunks, 'raw': data}

def parse_html_tables(html_path: Path) -> dict:
    """HTML에서 테이블별 정보 추출"""
    html_content = html_path.read_text(encoding='utf-8')
    
    tables = {}
    
    # 각 entity 섹션 추출
    entity_pattern = re.compile(
        r'<section class="entity"[^>]*id="([^"]+)">(.*?)</section>',
        re.DOTALL
    )
    
    for match in entity_pattern.finditer(html_content):
        table_id = match.group(1)
        section_html = match.group(2)
        
        # 테이블명 추출
        table_name_match = re.search(r'<h3><code>([^<]+)</code></h3>', section_html)
        if not table_name_match:
            continue
        table_name = table_name_match.group(1)
        
        # 컬럼 정보 추출
        columns = []
        col_pattern = re.compile(r'<tr><td><code>([^<]+)</code></td><td><code>([^<]+)</code></td></tr>')
        for col_match in col_pattern.finditer(section_html):
            columns.append({
                'name': col_match.group(1),
                'definition': col_match.group(2).replace('&lt;', '<').replace('&gt;', '>').replace('&#x27;', "'")
            })
        
        # 제약조건 추출
        constraints = []
        constraint_pattern = re.compile(r'<li><code>([^<]+)</code></li>')
        for const_match in constraint_pattern.finditer(section_html):
            constraint_text = const_match.group(1).replace('&lt;', '<').replace('&gt;', '>').replace('&#x27;', "'")
            constraints.append(constraint_text)
        
        tables[table_name] = {
            'columns': columns,
            'constraints': constraints
        }
    
    return tables

class PDFWriter:
    """간단한 PDF 작성기"""
    
    def __init__(self):
        self.objects = []
        self.current_obj = 1
        
    def add_object(self, content: str) -> int:
        """객체 추가"""
        obj_num = self.current_obj
        self.objects.append((obj_num, content))
        self.current_obj += 1
        return obj_num
    
    def create_pdf(self, pages: list) -> bytes:
        """PDF 생성"""
        # 카탈로그
        catalog_num = self.add_object("<< /Type /Catalog /Pages 2 0 R >>")
        
        # 페이지 트리
        kids = ' '.join([f"{3 + i * 3} 0 R" for i in range(len(pages))])
        pages_num = self.add_object(f"<< /Type /Pages /Kids [ {kids} ] /Count {len(pages)} >>")
        
        # 각 페이지와 콘텐츠
        font_num = None
        for page_data in pages:
            # 콘텐츠
            content_stream = page_data['content'].encode('latin-1', errors='replace')
            compressed = zlib.compress(content_stream)
            content_obj = f"<< /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n"
            content_num = self.current_obj
            self.objects.append((content_num, content_obj, compressed))
            self.current_obj += 1
            
            # 리소스 (폰트)
            if font_num is None:
                font_num = self.current_obj
                self.add_object("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
            
            # 이미지가 있다면
            img_ref = ""
            if 'image' in page_data:
                img_num = self.add_xobject_image(page_data['image'])
                img_ref = f" /XObject << /Im1 {img_num} 0 R >> "
            
            # 페이지
            page_obj = (
                f"<< /Type /Page /Parent 2 0 R "
                f"/Resources << /Font << /F1 {font_num} 0 R >> {img_ref}>> "
                f"/MediaBox [0 0 {page_data.get('width', 595)} {page_data.get('height', 842)}] "
                f"/Contents {content_num} 0 R >>"
            )
            self.add_object(page_obj)
        
        # PDF 조립
        pdf = bytearray(b'%PDF-1.4\n')
        
        offsets = []
        for obj in self.objects:
            offsets.append(len(pdf))
            obj_num = obj[0]
            pdf.extend(f"{obj_num} 0 obj\n".encode('latin-1'))
            
            if len(obj) == 2:  # 일반 객체
                pdf.extend(obj[1].encode('latin-1'))
            elif len(obj) == 3:  # 스트림 객체
                pdf.extend(obj[1].encode('latin-1'))
                pdf.extend(obj[2])
                pdf.extend(b'\nendstream')
            
            pdf.extend(b'\nendobj\n')
        
        # Xref
        xref_offset = len(pdf)
        pdf.extend(b'xref\n')
        pdf.extend(f"0 {len(offsets) + 1}\n".encode('latin-1'))
        pdf.extend(b'0000000000 65535 f \n')
        for offset in offsets:
            pdf.extend(f"{offset:010d} 00000 n \n".encode('latin-1'))
        
        # Trailer
        pdf.extend(f"trailer\n<< /Size {len(offsets) + 1} /Root 1 0 R >>\n".encode('latin-1'))
        pdf.extend(f"startxref\n{xref_offset}\n%%EOF\n".encode('latin-1'))
        
        return bytes(pdf)
    
    def add_xobject_image(self, png_data: dict) -> int:
        """PNG 이미지를 XObject로 추가"""
        ihdr = png_data['chunks']['IHDR']
        width, height = ihdr['width'], ihdr['height']
        idat = png_data['chunks']['IDAT']
        
        # IDAT 압축 해제
        try:
            raw_data = zlib.decompress(idat)
        except:
            raw_data = idat
        
        # RGBA -> RGB 변환 (간단히 처리)
        color_type = ihdr['color_type']
        if color_type == 6:  # RGBA
            # 필터 바이트 제거 및 알파 채널 제거
            rgb_rows = []
            bytes_per_pixel = 4
            scanline_len = 1 + width * bytes_per_pixel
            
            for y in range(height):
                offset = y * scanline_len
                if offset + scanline_len <= len(raw_data):
                    filter_byte = raw_data[offset]
                    row = raw_data[offset+1:offset+scanline_len]
                    # RGB만 추출 (알파 제거)
                    rgb_row = bytearray()
                    for x in range(0, len(row), 4):
                        if x + 2 < len(row):
                            rgb_row.extend(row[x:x+3])
                    rgb_rows.append(bytes(rgb_row))
            
            image_data = b''.join(rgb_rows)
            colorspace = '/DeviceRGB'
            bits_per_component = 8
        else:
            # RGB or Grayscale
            image_data = raw_data
            colorspace = '/DeviceRGB' if color_type == 2 else '/DeviceGray'
            bits_per_component = ihdr['bit_depth']
        
        compressed_img = zlib.compress(image_data)
        
        img_obj = (
            f"<< /Type /XObject /Subtype /Image "
            f"/Width {width} /Height {height} "
            f"/ColorSpace {colorspace} /BitsPerComponent {bits_per_component} "
            f"/Length {len(compressed_img)} /Filter /FlateDecode >>\nstream\n"
        )
        
        img_num = self.current_obj
        self.objects.append((img_num, img_obj, compressed_img))
        self.current_obj += 1
        
        return img_num

def create_text_content(text_lines: list, start_y: float = 750) -> str:
    """텍스트 콘텐츠 스트림 생성"""
    lines = ["BT", "/F1 10 Tf", f"50 {start_y} Td"]
    
    y_offset = 0
    for line in text_lines:
        # 특수 문자 이스케이프
        safe_line = line.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
        # UTF-8을 latin-1로 근사
        safe_line = safe_line.encode('ascii', errors='replace').decode('ascii')
        
        lines.append(f"({safe_line}) Tj")
        lines.append(f"0 -12 Td")
        y_offset += 12
    
    lines.append("ET")
    return '\n'.join(lines)

def main():
    base_dir = Path(__file__).parent
    docs_dir = base_dir / "docs"
    html_path = docs_dir / "ConstructionGearPlan_erd.html"
    output_pdf = docs_dir / "ConstructionGearPlan_erd.pdf"
    
    # ERD 이미지들 로드
    erd_images = []
    for i in range(1, 6):
        img_path = docs_dir / "image" / f"erd_{i}.png"
        if img_path.exists():
            print(f"이미지 로드: {img_path.name}")
            erd_images.append(read_png(img_path))
        else:
            print(f"경고: {img_path} 없음")
    
    # HTML 테이블 정보 파싱
    print(f"\nHTML 파싱: {html_path.name}")
    tables = parse_html_tables(html_path)
    print(f"테이블 발견: {len(tables)}개")
    
    # PDF 페이지 생성
    pdf_writer = PDFWriter()
    pages = []
    
    # 각 ERD 이미지마다 페이지 생성
    for i, img_data in enumerate(erd_images, 1):
        ihdr = img_data['chunks']['IHDR']
        img_width = ihdr['width']
        img_height = ihdr['height']
        
        # A4 가로 (842 x 595 pt)
        page_width = 842
        page_height = 595
        
        # 이미지 크기 조정
        scale = min(page_width / img_width, (page_height - 100) / img_height) * 0.9
        scaled_width = img_width * scale
        scaled_height = img_height * scale
        
        x = (page_width - scaled_width) / 2
        y = (page_height - scaled_height) / 2
        
        # 콘텐츠 스트림
        content = f"""q
{scaled_width} 0 0 {scaled_height} {x} {y} cm
/Im1 Do
Q
BT
/F1 12 Tf
50 {page_height - 30} Td
(ERD Diagram {i}/5) Tj
ET
"""
        
        pages.append({
            'content': content,
            'width': page_width,
            'height': page_height,
            'image': img_data
        })
        
        print(f"페이지 {i} 생성: ERD {i} ({img_width}x{img_height})")
    
    # 테이블 정보 페이지들 추가
    table_names = list(tables.keys())
    tables_per_page = 2
    
    for page_idx in range(0, len(table_names), tables_per_page):
        text_lines = []
        text_lines.append(f"=== Table Details (Page {page_idx//tables_per_page + 1}) ===")
        text_lines.append("")
        
        for table_name in table_names[page_idx:page_idx + tables_per_page]:
            table_data = tables[table_name]
            text_lines.append(f"Table: {table_name}")
            text_lines.append("-" * 60)
            
            # 컬럼 (처음 5개만)
            for col in table_data['columns'][:5]:
                col_line = f"  {col['name']}: {col['definition'][:60]}"
                text_lines.append(col_line)
            
            if len(table_data['columns']) > 5:
                text_lines.append(f"  ... ({len(table_data['columns']) - 5} more columns)")
            
            # 제약조건 (처음 2개만)
            if table_data['constraints']:
                text_lines.append("  Constraints:")
                for const in table_data['constraints'][:2]:
                    text_lines.append(f"    - {const[:70]}")
            
            text_lines.append("")
        
        content = create_text_content(text_lines)
        pages.append({
            'content': content,
            'width': 595,
            'height': 842
        })
        
        print(f"페이지 {len(pages)} 생성: 테이블 상세")
    
    # PDF 생성
    print(f"\nPDF 생성 중...")
    pdf_content = pdf_writer.create_pdf(pages)
    
    output_pdf.write_bytes(pdf_content)
    print(f"✓ PDF 생성 완료: {output_pdf}")
    print(f"  크기: {output_pdf.stat().st_size:,} bytes")
    print(f"  페이지 수: {len(pages)}")

if __name__ == "__main__":
    main()
