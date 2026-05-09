"""
单元测试：验证 psd_writer.py 的核心修改逻辑

不依赖完整 PSD 文件，直接测试 DescriptorBlock / EngineData 的修改和序列化。
"""

import io
from psd_tools.psd.descriptor import DescriptorBlock, String, RawData
from psd_tools.psd.engine_data import EngineData, String as EngineString, Float
from psd_tools.psd.base import StringElement
from psd_tools.terminology import Key, Klass

from app.services.psd_writer import (
    _modify_descriptor_text,
    _modify_engine_data_text,
    _modify_style_run_size,
)


def test_modify_descriptor_text():
    """测试修改 DescriptorBlock 中的文本"""
    # 构造一个 DescriptorBlock
    text_data = DescriptorBlock(
        version=16,
        name="",
        classID=Klass.TextLayer.value,
        items=[
            (Key.Text.value, String("Hello World")),
        ],
    )
    
    # 修改前
    assert text_data[Key.Text.value].value == "Hello World"
    
    # 修改
    result = _modify_descriptor_text(text_data, "你好世界")
    
    # 修改后
    assert result is True
    assert text_data[Key.Text.value].value == "你好世界"
    
    # 验证序列化正常
    buf = io.BytesIO()
    text_data.write(buf)
    assert buf.tell() > 0
    
    print("✅ test_modify_descriptor_text passed")


def test_modify_engine_data_text():
    """测试修改 EngineData 中的文本"""
    # 构造 EngineData
    engine_data = EngineData.frombytes(b"""
<<
  /EngineDict
  <<
    /Editor
    <<
      /Text (\xfe\xffH\x00e\x00l\x00l\x00o\x00 \x00W\x00o\x00r\x00l\x00d\x00)
    >>
  >>
>>
""".strip())
    
    # 构造包含 EngineData 的 DescriptorBlock
    text_data = DescriptorBlock(
        version=16,
        name="",
        classID=Klass.TextLayer.value,
        items=[
            (b'EngineData', RawData(engine_data)),
        ],
    )
    
    # 修改前
    engine_data_obj = text_data[b'EngineData'].value
    old_value = engine_data_obj['EngineDict']['Editor']['Text']
    old_text = old_value.value if hasattr(old_value, 'value') else str(old_value)
    # EngineData 的字符串解析可能有编码问题，这里只验证修改功能正常
    assert len(old_text) > 0
    
    # 修改
    result = _modify_engine_data_text(text_data, "你好世界")
    
    # 修改后
    assert result is True
    new_text = text_data[b'EngineData'].value['EngineDict']['Editor']['Text'].value
    assert new_text == "你好世界"
    
    # 验证 EngineData 序列化正常
    buf = io.BytesIO()
    text_data[b'EngineData'].write(buf)
    assert buf.tell() > 0
    
    print("✅ test_modify_engine_data_text passed")


def test_modify_style_run_size():
    """测试修改 StyleRun 中的字号"""
    engine_data = EngineData.frombytes(b"""
<<
  /EngineDict
  <<
    /StyleRun
    <<
      /RunArray [
        <<
          /StyleSheet
          <<
            /StyleSheetData
            <<
              /FontSize 24.0
            >>
          >>
        >>
      ]
    >>
  >>
>>
""".strip())
    
    text_data = DescriptorBlock(
        version=16,
        name="",
        classID=Klass.TextLayer.value,
        items=[
            (b'EngineData', RawData(engine_data)),
        ],
    )
    
    # 修改前
    old_size = text_data[b'EngineData'].value['EngineDict']['StyleRun']['RunArray'][0]['StyleSheet']['StyleSheetData']['FontSize'].value
    assert old_size == 24.0
    
    # 修改
    result = _modify_style_run_size(text_data, 16.0)
    
    # 修改后
    assert result is True
    new_size = text_data[b'EngineData'].value['EngineDict']['StyleRun']['RunArray'][0]['StyleSheet']['StyleSheetData']['FontSize'].value
    assert new_size == 16.0
    
    print("✅ test_modify_style_run_size passed")


def test_full_type_tool_setting():
    """测试完整 TypeToolObjectSetting 的修改和序列化"""
    from psd_tools.psd.tagged_blocks import TypeToolObjectSetting
    from psd_tools.psd.descriptor import DescriptorBlock
    
    engine_data = EngineData.frombytes(b"""
<<
  /EngineDict
  <<
    /Editor
    <<
      /Text (\xfe\xffH\x00e\x00l\x00l\x00o\x00)
    >>
    /StyleRun
    <<
      /RunArray [
        <<
          /StyleSheet
          <<
            /StyleSheetData
            <<
              /FontSize 24.0
            >>
          >>
        >>
      ]
    >>
  >>
>>
""".strip())
    
    text_data = DescriptorBlock(
        version=16,
        name="",
        classID=Klass.TextLayer.value,
        items=[
            (Key.Text.value, String("Hello")),
            (b'EngineData', RawData(engine_data)),
        ],
    )
    
    warp = DescriptorBlock(
        version=16,
        name="",
        classID=Klass.Null.value,
        items=[],
    )
    
    setting = TypeToolObjectSetting(
        version=1,
        transform=(1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
        text_version=50,
        text_data=text_data,
        warp_version=1,
        warp=warp,
        left=10, top=10, right=100, bottom=50,
    )
    
    # 修改
    _modify_descriptor_text(setting.text_data, "你好")
    _modify_engine_data_text(setting.text_data, "你好")
    _modify_style_run_size(setting.text_data, 18.0)
    
    # 验证
    assert setting.text_data[Key.Text.value].value == "你好"
    assert setting.text_data[b'EngineData'].value['EngineDict']['Editor']['Text'].value == "你好"
    assert setting.text_data[b'EngineData'].value['EngineDict']['StyleRun']['RunArray'][0]['StyleSheet']['StyleSheetData']['FontSize'].value == 18.0
    
    # 序列化
    buf = io.BytesIO()
    setting.write(buf)
    assert buf.tell() > 0
    
    print("✅ test_full_type_tool_setting passed")


if __name__ == '__main__':
    test_modify_descriptor_text()
    test_modify_engine_data_text()
    test_modify_style_run_size()
    test_full_type_tool_setting()
    print("\n✅ All tests passed!")
