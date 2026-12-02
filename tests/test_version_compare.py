import re

def version_parts(value):
    nums = re.findall(r"\d+", value)
    return tuple(int(x) for x in nums[:4]) if nums else (0,)

def compare(a, b):
    aa, bb = version_parts(a), version_parts(b)
    return (aa > bb) - (aa < bb)

def test_semantic_version_comparison():
    assert compare("1.2.0", "1.1.9") > 0
    assert compare("2.0", "2.0.0") == 0
    assert compare("1.0.0", "1.0.1") < 0
