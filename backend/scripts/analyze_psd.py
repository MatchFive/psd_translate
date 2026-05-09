from pytoshop import PsdFile
from pytoshop import layers as ls
from pytoshop import tagged_block as tb
import io

def analyze_psd(path: str):
    """分析 PSD 文件的所有 tagged blocks"""
    with open(path, 'rb') as f:
        psd = PsdFile.read(f)
    
    print(f"PSD: {path}")
    print(f"  Size: {psd.width}x{psd.height}")
    print(f"  Mode: {psd.color_mode}")
    print(f"  Depth: {psd.depth}")
    print()
    
    # 图层信息
    lmi = psd.layer_and_mask_info
    if lmi and lmi.layer_info:
        print(f"Layers: {len(lmi.layer_info.layers)}")
        print()
        
        for i, layer_record in enumerate(lmi.layer_info.layers):
            print(f"Layer {i}: {layer_record.name}")
            print(f"  ID: {getattr(layer_record, 'layer_id', 'N/A')}")
            print(f"  Bbox: ({layer_record.left}, {layer_record.top}, {layer_record.right}, {layer_record.bottom})")
            print(f"  Tagged Blocks ({len(layer_record.blocks)}):")
            
            for code, block in layer_record.blocks.items():
                print(f"    [{code.decode('ascii', errors='replace')}] {type(block).__name__} len={block.data_length(psd.header)}")
                
                # 特殊处理 TySh
                if code == b'TySh':
                    print(f"      -> TypeTool block found!")
                    # 尝试读取前几字节看看结构
                    data = block.data
                    if data:
                        print(f"      -> Data preview (first 64 bytes): {data[:64].hex()}")
                        print(f"      -> Data preview (first 64 bytes as ASCII): {data[:64]}")
            
            print()

if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        analyze_psd(sys.argv[1])
    else:
        print("Usage: python analyze_psd.py <psd_file>")
