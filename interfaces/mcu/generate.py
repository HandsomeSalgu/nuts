#!/usr/bin/env python3
"""messages.yaml → Python 모듈·C 헤더 생성.

  python3 interfaces/mcu/generate.py           # 생성 파일을 다시 쓴다
  python3 interfaces/mcu/generate.py --check   # 생성 파일이 yaml 과 같은지만 본다
                                               # (다르면 종료 코드 1)

생성 파일은 커밋한다. Pi 배포(robot/rpi/deploy.sh)는 robot/ 만 보내므로
Python 모듈을 robot/ 안에 둔다.
"""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).with_name("messages.yaml")
PY_OUT = ROOT / "robot/src/mm_drivers/nodes/mcu_messages.py"
C_OUT = ROOT / "firmware/common/mcu_proto/mcu_messages.h"
C_VECTORS_OUT = ROOT / "firmware/common/mcu_proto/test/mcu_test_vectors.h"

# 형 → (struct 문자, C 형, 바이트 수)
TYPES = {
    "u8": ("B", "uint8_t", 1),
    "u16": ("H", "uint16_t", 2),
    "u32": ("I", "uint32_t", 4),
    "i16": ("h", "int16_t", 2),
    "i32": ("i", "int32_t", 4),
    "f32": ("f", "float", 4),
}
HEADER = (
    "생성 파일 - 고치지 말 것.\n"
    "원본 interfaces/mcu/messages.yaml, 다시 만들기 python3 interfaces/mcu/generate.py"
)


def load(path: Path = SOURCE) -> dict:
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    ids = [m["id"] for m in spec["messages"]]
    if len(ids) != len(set(ids)):
        raise ValueError("messages.yaml: 같은 ID 가 두 번 있다")
    for m in spec["messages"]:
        if length(m) > 8:
            raise ValueError(f"{m['name']}: 데이터가 8바이트를 넘는다 ({length(m)})")
    return spec


def length(msg: dict) -> int:
    return sum(TYPES[f["type"]][2] for f in msg["fields"])


def struct_format(msg: dict) -> str:
    return "<" + "".join(TYPES[f["type"]][0] for f in msg["fields"])


def class_name(name: str) -> str:
    return "".join(part.capitalize() for part in name.split("_"))


def bit_range(key) -> tuple[int, int]:
    """bits 키 (0 또는 "1-2") → (시작 비트, 비트 수)."""
    if isinstance(key, int):
        return key, 1
    lo, hi = (int(x) for x in str(key).split("-"))
    return lo, hi - lo + 1


def constants(msg: dict) -> list[tuple[str, int, str]]:
    """(이름, 값, 주석) — enum 값, 비트 마스크·시작 위치."""
    out = []
    for f in msg["fields"]:
        prefix = f"{msg['name']}_{f['name'].upper()}"
        for value, label in (f.get("enum") or {}).items():
            out.append((f"{prefix}_{label}", value, ""))
        for key, bit in (f.get("bits") or {}).items():
            start, width = bit_range(key)
            mask = ((1 << width) - 1) << start
            out.append((f"{msg['name']}_{bit['name']}", mask, bit.get("note", "")))
            if width > 1:
                out.append((f"{msg['name']}_{bit['name']}_SHIFT", start, ""))
    return out


def python_source(spec: dict) -> str:
    lines = [
        f'"""{HEADER}.',
        "",
        "메시지 데이터(프레임의 DATA 부분) ↔ NamedTuple. 프레임 틀·CRC 는 mcu_frame.py.",
        '"""',
        "",
        "import struct",
        "from typing import NamedTuple",
        "",
        f'VERSION = "{spec["version"]}"',
        "",
    ]
    for m in spec["messages"]:
        lines.append(f"ID_{m['name']} = 0x{m['id']:03X}")
    lines.append("")
    for m in spec["messages"]:
        for name, value, note in constants(m):
            if note:
                lines.append(f"# {note}")
            lines.append(f"{name} = 0x{value:02X}")
    for m in spec["messages"]:
        lines += ["", "", f"class {class_name(m['name'])}(NamedTuple):"]
        lines += [f'    """{m["name"]} ({m["status"]})."""', ""]
        for f in m["fields"]:
            kind = "float" if f["type"] == "f32" else "int"
            lines.append(f"    {f['name']}: {kind}")
    lines += ["", "", "_FORMATS = {"]
    for m in spec["messages"]:
        cls = class_name(m["name"])
        lines.append(f'    ID_{m["name"]}: ("{m["name"]}", "{struct_format(m)}", {cls}),')
    lines += [
        "}",
        "_IDS = {cls: msg_id for msg_id, (_name, _fmt, cls) in _FORMATS.items()}",
        "",
        "",
        "def name(msg_id: int) -> str:",
        '    return _FORMATS[msg_id][0] if msg_id in _FORMATS else f"0x{msg_id:03X}"',
        "",
        "",
        "def pack(msg: NamedTuple) -> tuple[int, bytes]:",
        '    """메시지 → (ID, 데이터). 범위를 넘는 값은 ValueError."""',
        "    msg_id = _IDS[type(msg)]",
        "    try:",
        "        return msg_id, struct.pack(_FORMATS[msg_id][1], *msg)",
        "    except struct.error as err:",
        '        raise ValueError(f"{_FORMATS[msg_id][0]}: {err}") from err',
        "",
        "",
        "def unpack(msg_id: int, data: bytes):",
        '    """(ID, 데이터) → 메시지. 모르는 ID 는 None, 길이가 틀리면 ValueError."""',
        "    if msg_id not in _FORMATS:",
        "        return None",
        "    msg_name, fmt, cls = _FORMATS[msg_id]",
        "    if len(data) != struct.calcsize(fmt):",
        "        size = struct.calcsize(fmt)",
        '        raise ValueError(f"{msg_name}: {size}바이트여야 함: {len(data)}바이트")',
        "    return cls(*struct.unpack(fmt, data))",
        "",
    ]
    return "\n".join(lines)


C_HELPERS = """\
static inline void mcu_put_u16(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
}
static inline void mcu_put_u32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}
static inline uint16_t mcu_get_u16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }
static inline uint32_t mcu_get_u32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static inline void mcu_put_f32(uint8_t *p, float v)
{
    uint32_t u;
    memcpy(&u, &v, 4);
    mcu_put_u32(p, u);
}
static inline float mcu_get_f32(const uint8_t *p)
{
    uint32_t u = mcu_get_u32(p);
    float v;
    memcpy(&v, &u, 4);
    return v;
}
"""

C_PUT = {
    "u8": "p[{o}] = m->{f};",
    "u16": "mcu_put_u16(p + {o}, m->{f});",
    "u32": "mcu_put_u32(p + {o}, m->{f});",
    "i16": "mcu_put_u16(p + {o}, (uint16_t)m->{f});",
    "i32": "mcu_put_u32(p + {o}, (uint32_t)m->{f});",
    "f32": "mcu_put_f32(p + {o}, m->{f});",
}
C_GET = {
    "u8": "m->{f} = p[{o}];",
    "u16": "m->{f} = mcu_get_u16(p + {o});",
    "u32": "m->{f} = mcu_get_u32(p + {o});",
    "i16": "m->{f} = (int16_t)mcu_get_u16(p + {o});",
    "i32": "m->{f} = (int32_t)mcu_get_u32(p + {o});",
    "f32": "m->{f} = mcu_get_f32(p + {o});",
}


def c_source(spec: dict) -> str:
    out = [
        "/* " + HEADER.replace("\n", "\n * ") + ". */",
        "#ifndef MCU_MESSAGES_H",
        "#define MCU_MESSAGES_H",
        "",
        "#include <stdint.h>",
        "#include <string.h>",
        "",
        f'#define MCU_PROTO_VERSION "{spec["version"]}"',
        "",
    ]
    for m in spec["messages"]:
        out.append(f"#define MCU_ID_{m['name']} 0x{m['id']:03X}u")
        out.append(f"#define MCU_LEN_{m['name']} {length(m)}u")
    out.append("")
    for m in spec["messages"]:
        for cname, value, _note in constants(m):
            out.append(f"#define MCU_{cname} 0x{value:02X}u")
    out += ["", C_HELPERS]
    for m in spec["messages"]:
        lower = m["name"].lower()
        out.append(f"/* {m['name']} ({m['status']}) */")
        out.append("typedef struct {")
        for f in m["fields"]:
            out.append(f"    {TYPES[f['type']][1]} {f['name']};")
        out.append(f"}} mcu_{lower}_t;")
        out.append("")
        offset, puts, gets = 0, [], []
        for f in m["fields"]:
            puts.append("    " + C_PUT[f["type"]].format(o=offset, f=f["name"]))
            gets.append("    " + C_GET[f["type"]].format(o=offset, f=f["name"]))
            offset += TYPES[f["type"]][2]
        out.append(f"static inline void mcu_pack_{lower}(const mcu_{lower}_t *m, uint8_t *p)")
        out += ["{", *puts, "}"]
        out.append(f"static inline void mcu_unpack_{lower}(const uint8_t *p, mcu_{lower}_t *m)")
        out += ["{", *gets, "}", ""]
    out += ["#endif /* MCU_MESSAGES_H */", ""]
    return "\n".join(out)


def c_vectors_source(spec: dict) -> str:
    """test_vectors → C 배열 (펌웨어 호스트 테스트용)."""
    ids = {m["name"]: m["id"] for m in spec["messages"]}
    out = [
        "/* " + HEADER.replace("\n", "\n * ") + ". */",
        "#ifndef MCU_TEST_VECTORS_H",
        "#define MCU_TEST_VECTORS_H",
        "",
        "#include <stdint.h>",
        "",
        "typedef struct {",
        "    const char *name;",
        "    uint16_t id;",
        "    uint8_t len;",
        "    uint8_t data[8];",
        "    uint8_t frame_len;",
        "    uint8_t frame[14];",
        "} mcu_test_vector_t;",
        "",
        "static const mcu_test_vector_t MCU_TEST_VECTORS[] = {",
    ]
    for vec in spec["test_vectors"]:
        frame = bytes.fromhex(vec["frame_hex"])
        data = frame[4 : 4 + frame[3]]
        out.append(
            f'    {{"{vec["message"]}", 0x{ids[vec["message"]]:03X}u, {len(data)}u, '
            f"{{{', '.join(f'0x{b:02X}' for b in data) or '0'}}}, {len(frame)}u,"
        )
        out.append(f"     {{{', '.join(f'0x{b:02X}' for b in frame)}}}}},")
    out += [
        "};",
        "#define MCU_TEST_VECTOR_COUNT (sizeof(MCU_TEST_VECTORS) / sizeof(MCU_TEST_VECTORS[0]))",
        "",
        "#endif /* MCU_TEST_VECTORS_H */",
        "",
    ]
    return "\n".join(out)


def outputs(spec: dict) -> dict[Path, str]:
    return {
        PY_OUT: python_source(spec),
        C_OUT: c_source(spec),
        C_VECTORS_OUT: c_vectors_source(spec),
    }


def main(argv: list[str]) -> int:
    spec = load()
    stale = []
    for path, text in outputs(spec).items():
        if path.exists() and path.read_text(encoding="utf-8") == text:
            continue
        if "--check" in argv:
            stale.append(path)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"썼다: {path.relative_to(ROOT)}")
    for path in stale:
        rel = path.relative_to(ROOT)
        print(f"생성 파일이 messages.yaml 과 다르다: {rel} (python3 interfaces/mcu/generate.py)")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
