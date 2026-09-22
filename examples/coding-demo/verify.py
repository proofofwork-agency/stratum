"""Small executable acceptance suite with a real JUnit result, stdlib only."""
import sys
import xml.etree.ElementTree as ET

from arithmetic import add

suite = ET.Element("testsuite")
failures = 0
for a, b, expected in [(3, 2, 5), (-1, 1, 0), (0, 0, 0)]:
    case = ET.SubElement(suite, "testcase", name=f"add({a},{b})")
    try:
        assert add(a, b) == expected, f"Expected {expected}, got {add(a, b)}"
    except Exception as exc:
        failures += 1
        ET.SubElement(case, "failure").text = str(exc)
        print(str(exc))
ET.ElementTree(suite).write(sys.argv[1])
raise SystemExit(bool(failures))
