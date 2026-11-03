import sys
from types import ModuleType, SimpleNamespace

import pytest

from voicebridge.readers import read_doc_legacy


@pytest.mark.parametrize("fail_open", [False, True])
def test_legacy_doc_uses_isolated_word_disables_macros_and_releases_com(monkeypatch, fail_open):
    events = []
    document = SimpleNamespace(Content=SimpleNamespace(Text="  Sample text  "), Close=lambda _: events.append("close"))
    word = SimpleNamespace(AutomationSecurity=1, Quit=lambda: events.append("quit"))

    def open_document(_path, **kwargs):
        assert word.AutomationSecurity == 3
        assert kwargs == {"ReadOnly": True, "AddToRecentFiles": False, "Visible": False}
        if fail_open:
            raise RuntimeError("document open failed")
        return document

    def dispatch(name):
        assert name == "Word.Application"
        events.append("dispatch")
        return word

    word.Documents = SimpleNamespace(Open=open_document)
    client = ModuleType("win32com.client")
    client.DispatchEx = dispatch
    package = ModuleType("win32com")
    package.client = client
    monkeypatch.setitem(sys.modules, "win32com", package)
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    monkeypatch.setitem(sys.modules, "pythoncom", SimpleNamespace(
        COINIT_APARTMENTTHREADED=2,
        CoInitializeEx=lambda mode: events.append(("initialize", mode)),
        CoUninitialize=lambda: events.append("uninitialize"),
    ))
    if fail_open:
        with pytest.raises(ValueError, match="document open failed"):
            read_doc_legacy("sample.doc")
    else:
        assert read_doc_legacy("sample.doc") == "Sample text"
    assert events[0] == ("initialize", 2)
    assert events[-2:] == ["quit", "uninitialize"]
    assert word.AutomationSecurity == 1
    assert ("close" in events) is not fail_open
