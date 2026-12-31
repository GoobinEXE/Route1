"""Passos do assistente nativo (paridade com wizard.js)."""

from services.wizard_flow import build_steps, initial_step


def test_sd_new_has_stage_steps():
    steps = build_steps("sd-new")
    ids = [s["id"] for s in steps]
    assert "model" in ids
    assert "stage1" in ids
    assert "stage2" in ids
    assert "hiya-install" in ids
    assert ids[-1] == "done-sd"


def test_flash_new_requires_brand_for_full_path():
    stub = build_steps("flash-new", brand="")
    assert stub[0]["id"] == "brand"
    assert len(stub) == 1
    full = build_steps("flash-new", brand="r4")
    ids = [s["id"] for s in full]
    assert "format-warn" in ids
    assert "kernel-install" in ids
    assert ids[-1] == "done-flash"


def test_dspico_fw_steps():
    steps = build_steps("dspico-fw")
    assert steps[0]["id"] == "bootsel"
    assert any(s["bodyKind"] == "flash_uf2" for s in steps)


def test_initial_step():
    s = initial_step("sd-update")
    assert s["id"] == "select-lateral"


def test_flash_new_gei_brand():
    full = build_steps("flash-new", brand="gei")
    ids = [s["id"] for s in full]
    assert "format-warn" in ids
    assert "kernel-install" in ids
    assert any("Galaxy Eagle i" in s["title"] for s in full)
    assert ids[-1] == "done-flash"


def test_n3ds_is_a_shortcut_without_steps():
    # O cartão "3DS" do guia só abre a tela #n3ds.
    assert build_steps("n3ds") == []
    assert initial_step("n3ds")["id"] == "home"


def test_emunand_and_sdnand_are_complete_guided_flows():
    hiya = [s["id"] for s in build_steps("hiya")]
    assert hiya == [
        "hiya-unlaunch", "hiya-card", "hiya-nand", "hiya-install", "hiya-opts", "done-hiya",
    ]
    emunand = [s["id"] for s in build_steps("emunand")]
    assert emunand == ["emu-card", "emu-files", "emu-bios", "done-emu"]


def test_new_flows_match_the_ui_steps():
    import re
    from pathlib import Path

    js = (Path(__file__).parent.parent / "static" / "wizard.js").read_text(encoding="utf-8")
    for goal, fn in (("hiya", "buildHiyaSteps"), ("emunand", "buildEmunandSteps")):
        start = js.index(f"function {fn}(")
        body = js[start : js.index("\n  }\n", start)]
        ui = list(zip(re.findall(r'\bid: "([^"]+)"', body), re.findall(r'title: "([^"]+)"', body)))
        assert ui == [(s["id"], s["title"]) for s in build_steps(goal)]
        # O bloco do guia abre o percurso, e não outra tela.
        assert f"Wizard.startGoal('{goal}')" in js


def test_softmod_shows_how_to_boot_the_sdnand_after_installing_it():
    for goal in ("sd-new", "sd-update"):
        ids = [s["id"] for s in build_steps(goal)]
        assert ids[ids.index("hiya-install") + 1] == "hiya-opts"


def test_card_check_answers_every_click():
    """
    O botão de verificação refazia a leitura e desenhava o mesmo texto, e um erro
    repetido era ignorado: para o usuário, o clique não fazia nada.
    """
    from pathlib import Path

    js = (Path(__file__).parent.parent / "static" / "wizard.js").read_text(encoding="utf-8")
    start = js.index("function wireCheck(")
    body = js[start : js.index("\n  }\n", start)]
    assert "Verificando…" in body and "Verificado às" in body
    assert "escapeHtml(res.error)" in body
    # Todo botão «Verificar cartão» do guia passa por wireCheck.
    import re

    ids = set(re.findall(r'id="([\w-]+)"[^>]*>Verificar cartão<', js))
    assert ids == {"wiz-check", "wiz-hiya-check", "wiz-nand-check"}
    wired = set(re.findall(r'wireCheck\(\s*"([\w-]+)"', js))
    assert ids <= wired
