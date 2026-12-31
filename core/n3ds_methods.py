"""Escolha do método de desbloqueio do Nintendo 3DS e texto de cada método.

Port do selecionador do 3DS Hacks Guide (https://3ds.hacks.guide/, código em
https://github.com/hacks-guide/Guide_3DS, licença MIT; Copyright (C) 2023
Gruetzig, 2024 DannyAAM, 2024-2025 Nintendo Homebrew): ``selecting.js``,
``common.js``, ``soundhax-link.js`` e ``skater-link.js``. Os passos resumem em
português as páginas do mesmo guia.

Módulo puro: não toca no cartão nem na rede.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Optional

GUIDE_BASE = "https://3ds.hacks.guide/"

MODEL_OLD = "old"
MODEL_NEW = "new"
MODELS = (MODEL_OLD, MODEL_NEW)

REGION_LABELS = {
    "U": "Américas (USA)",
    "E": "Europa e Austrália (EUR)",
    "J": "Japão (JPN)",
    "K": "Coreia do Sul (KOR)",
    "C": "China continental (CHN)",
    "T": "Taiwan (TWN)",
}

# common.js grafa a China como "cnh", mas o arquivo no repositório do Soundhax
# chama-se "soundhax-chn-…": o link do guia para essa região não existe.
_REGION_FILE = {"U": "usa", "E": "eur", "J": "jpn", "K": "kor", "C": "chn", "T": "twn"}

# Maior "minor" publicado para cada "major" (common.js).
_MAX_MINOR = {
    0: -1,
    1: 1,
    2: 2,
    3: 1,
    4: 5,
    5: 1,
    6: 4,
    7: 2,
    8: 1,
    9: 9,
    10: 7,
    11: 17,
}

# SSLoth: minor da 11.x → NVer exigido.
_SSLOTH_USA_EUR = {
    4: 37,
    5: 38,
    6: 39,
    7: 40,
    8: 41,
    9: 42,
    10: 43,
    11: 43,
    12: 44,
    13: 45,
}
_SSLOTH_KOR_ANY = {9: 36, 10: 37, 12: 38, 13: 39}
_SSLOTH_KOR_NEW_ONLY = {4: 33, 5: 34, 6: 35, 7: 35, 8: 35}
# As mesmas tabelas servem de régua: o NVer nunca diminui de uma versão para a seguinte.
_NVER_BY_REGION = {
    "U": _SSLOTH_USA_EUR,
    "E": _SSLOTH_USA_EUR,
    "K": {**_SSLOTH_KOR_NEW_ONLY, **_SSLOTH_KOR_ANY},
}

_VERSION_RE = re.compile(
    r"^\s*(?P<prefix>[A-Za-z][^\d]*?)?\s*"
    r"(?P<major>\d{1,2})\s*\.\s*(?P<minor>\d{1,2})\s*\.\s*(?P<patch>\d{1,2})"
    r"\s*[-‐-―−]\s*(?P<nver>\d{1,3})\s*(?P<region>[A-Za-z])\s*$",
    re.ASCII,
)
_MAX_VERSION_TEXT = 64


# --- Textos -------------------------------------------------------------------

_REQ_FAT32 = "Cartão SD do 3DS formatado em FAT32 (não é o microSD do DSPico)."
_REQ_BATTERY = "Bateria carregada ou carregador ligado durante a instalação."

_RED_TEXT = (
    "Texto vermelho em qualquer linha da tela de baixo do SafeB9SInstaller significa "
    "parar: não insista, desligue o console e consulte a página de problemas do guia."
)
_PROXY_NO_UPDATE = (
    "Com o proxy configurado, nunca aceite uma atualização do sistema fora do passo "
    "que manda fazer isso. Uma atualização de verdade fecha a brecha usada aqui."
)

_STEPS_PROXY_ON = [
    "Confirme que o console já tem uma conexão Wi-Fi funcionando.",
    "Abra Configurações do Console > Configurações de Internet > Configurações de Conexão.",
    "Toque na sua conexão, depois em Alterar Configurações, vá para a página seguinte "
    "(seta para a direita) e abra Configurações de Proxy.",
    "Escolha Sim e toque em Configuração Detalhada. No servidor proxy digite "
    "ssloth.nintendohomebrew.com e na porta digite 8080.",
    "Toque em OK, em Salvar e em Testar. O teste de conexão precisa dar certo; toque "
    "em OK para continuar.",
]
_STEPS_PROXY_OFF = [
    "Desfaça o proxy: volte em Configurações do Console > Configurações de Internet > "
    "Configurações de Conexão > sua conexão > Alterar Configurações > página seguinte > "
    "Configurações de Proxy, escolha Não, toque em OK, Salvar e Testar.",
    "Desligue o console.",
    "Se a atualização do sistema na finalização der erro, volte às configurações da "
    "conexão, deixe o DNS em automático e o proxy em Não, e tente de novo.",
]
_STEPS_INSTALL_B9S = [
    "No SafeB9SInstaller, confira a tela de baixo e digite a sequência de botões "
    "mostrada na tela de cima para instalar o boot9strap. Se aparecer texto vermelho "
    "e nenhuma sequência for pedida, pare.",
]
_STEPS_LUMA_CONFIG = [
    "O console abre o menu de configuração do Luma3DS. Deixe todas as opções como "
    "estão e aperte START para salvar e reiniciar.",
    "O Menu HOME aparece igual ao de antes: o Luma3DS não muda a aparência dele.",
]
_STEPS_FINISH = [
    "Confirme o desbloqueio: desligue o console e ligue segurando SELECT. O menu do "
    "Luma3DS precisa abrir. Se não abrir, não atualize o sistema e repita o método.",
    "Continue pela finalização.",
]
_STEP_REBOOT = "Quando a instalação terminar, aperte A para reiniciar."
_WARN_LUMA_LED = (
    "Se o LED de notificação ficar branco e o console desligar ao ligar, falta o "
    "boot.firm do Luma3DS na raiz do cartão do 3DS."
)

METHODS: dict[str, dict[str, Any]] = {
    "ntrboot": {
        "id": "ntrboot",
        "title": "ntrboot com o DSPico",
        "summary": (
            "O cartucho com firmware híbrido abre o instalador antes do sistema. "
            "Funciona em qualquer modelo, região e versão."
        ),
        "automated": True,
        "guide_url": GUIDE_BASE + "installing-boot9strap-(ntrboot)",
        "requirements": [
            "DSPico com firmware híbrido (ntrboot + uso normal) já gravado.",
            "microSD vazio dentro do DSPico: o cartucho só dispara o ntrboot com um "
            "cartão inserido, e nenhum arquivo precisa ser copiado para ele.",
            "Ímã que ative o modo de espera do console, nos modelos que fecham. No 2DS "
            "antigo (sem dobradiça) use a chave de modo de espera.",
            _REQ_FAT32,
            _REQ_BATTERY,
        ],
        "console_steps": [
            "Depois de preparar o cartão pelo app, coloque-o no 3DS e ligue o console.",
            "Com o console ligado, passe o ímã pela carcaça até achar o ponto em que a "
            "tela apaga. No 2DS antigo este passo não é necessário.",
            "Desligue o console e insira o DSPico com o microSD vazio.",
            "Deixe o ímã nesse ponto, perto dos botões A, B, X e Y. No 2DS antigo, "
            "ligue a chave de modo de espera.",
            "Segure START + SELECT + X + POWER por alguns segundos e solte. Pode ser "
            "preciso tentar algumas vezes.",
            "Quando o SafeB9SInstaller abrir, tire o ímã. No 2DS antigo, desligue a "
            "chave de modo de espera.",
            *_STEPS_INSTALL_B9S,
            "Quando a instalação terminar, segure POWER até o console desligar.",
            "Volte o cartão do 3DS ao computador e use a fase do Luma3DS neste app. Até "
            "lá, o console só abre na tela do SafeB9SInstaller.",
            "Devolva o cartão ao 3DS e ligue o console.",
            *_STEPS_LUMA_CONFIG,
            *_STEPS_FINISH,
        ],
        "warnings": [
            _RED_TEXT,
            "Entre a instalação do boot9strap e a fase do Luma3DS, o console só abre no "
            "SafeB9SInstaller. Isso é esperado e termina quando o Luma3DS for copiado.",
            "Só faça a fase do Luma3DS depois que o SafeB9SInstaller confirmar a "
            "instalação no console.",
            _WARN_LUMA_LED,
        ],
    },
    "soundhax": {
        "id": "soundhax",
        "title": "Soundhax",
        "summary": (
            "Um arquivo de áudio aberto no Nintendo 3DS Sound inicia o instalador. "
            "Versões 1.0 a 11.3."
        ),
        "automated": True,
        "guide_url": GUIDE_BASE + "installing-boot9strap-(soundhax)",
        "requirements": [
            "Console na versão 1.0.0 a 11.3.0. O arquivo de áudio muda conforme modelo, "
            "região e versão, então confira o que foi informado.",
            _REQ_FAT32,
            _REQ_BATTERY,
        ],
        "console_steps": [
            "Coloque o cartão preparado no 3DS e ligue o console.",
            "Abra o Nintendo 3DS Sound. Se aparecerem as dicas do passarinho, passe por "
            "todas, feche o aplicativo normalmente e abra de novo.",
            "Entre em /SDCARD e toque a faixa \"<3 nedwill 2016\". Pode ser preciso "
            "repetir até dez vezes.",
            "Se o console travar, segure POWER até desligar e tente de novo.",
            *_STEPS_INSTALL_B9S,
            _STEP_REBOOT,
            *_STEPS_LUMA_CONFIG,
            *_STEPS_FINISH,
        ],
        "warnings": [
            _RED_TEXT,
            "A mensagem \"Could not play\" (não foi possível reproduzir) indica versão "
            "incompatível ou arquivo de outra região ou modelo: confira a versão e "
            "prepare o cartão de novo.",
            "Não atualize o console antes de terminar.",
            _WARN_LUMA_LED,
        ],
    },
    "ssloth": {
        "id": "ssloth",
        "title": "SSLoth-Browser",
        "summary": (
            "Um proxy libera o navegador sem atualizar o console, e uma página abre o "
            "instalador. Versões 11.4 a 11.13 com o navegador correspondente."
        ),
        "automated": True,
        "guide_url": GUIDE_BASE + "installing-boot9strap-(ssloth-browser)",
        "requirements": [
            "Console USA, EUR ou KOR na versão 11.4.0 a 11.13.0, com o número depois do "
            "hífen (NVer) correspondente.",
            "Wi-Fi configurado no console.",
            _REQ_FAT32,
            _REQ_BATTERY,
        ],
        "console_steps": [
            "Coloque o cartão preparado no 3DS e ligue o console.",
            *_STEPS_PROXY_ON,
            "Toque em Voltar duas vezes e em Fechar para retornar ao Menu HOME.",
            "Abra o Navegador de Internet e digite https://zoogie.github.io/web/nbhax/ .",
            "Nos avisos 012-1511, 032-1809 ou 032-1820, aperte A para permitir a conexão.",
            "Se aparecer um pedido para atualizar o console, PARE: não aceite. Refaça a "
            "configuração do proxy desde o início.",
            "Toque em PROCEED TO HAXX. Se der certo, o SafeB9SInstaller abre.",
            *_STEPS_INSTALL_B9S,
            _STEP_REBOOT,
            *_STEPS_LUMA_CONFIG,
            *_STEPS_PROXY_OFF,
            *_STEPS_FINISH,
        ],
        "warnings": [
            "Nunca aceite um pedido de atualização do console durante este método. O "
            "pedido significa que o proxy não está configurado direito.",
            _RED_TEXT,
            "Deixe o proxy ativo só durante o processo e desfaça-o no final.",
            _WARN_LUMA_LED,
        ],
    },
    "safecerthax": {
        "id": "safecerthax",
        "title": "safecerthax",
        "summary": (
            "Usa a atualização do Modo de Segurança para abrir o instalador. Só para "
            "Old 3DS, Old 3DS XL e Old 2DS, versões 1.0 a 11.14."
        ),
        "automated": True,
        "guide_url": GUIDE_BASE + "installing-boot9strap-(safecerthax)",
        "requirements": [
            "Old 3DS, Old 3DS XL ou Old 2DS na versão 1.0.0 a 11.14.0. Não funciona em "
            "nenhum modelo New.",
            "Botões L e R funcionando. Teste antes: no Menu HOME, aperte L e R juntos; "
            "a câmera precisa abrir.",
            "Wi-Fi configurado no console.",
            _REQ_FAT32,
            _REQ_BATTERY,
        ],
        "console_steps": [
            "Ligue o console e, no Menu HOME, aperte L e R juntos. Se a câmera não "
            "abrir, este método não serve para o seu console: use o MSET9 (versões 11.4 "
            "em diante) ou o ntrboot.",
            "Desligue o console, coloque o cartão preparado e ligue de novo.",
            *_STEPS_PROXY_ON,
            "Desligue o console.",
            "Com ele desligado, segure L + R + direcional para cima + A e ligue. "
            "Continue segurando até abrir o Modo de Segurança (tela de atualização).",
            "Toque em OK e depois em Aceito. Com o proxy ativo não há atualização: esta "
            "tela faz parte do método e só vale aqui.",
            "A atualização falha com o código 003-1099. Isso é esperado; toque em OK e o "
            "SafeB9SInstaller abre.",
            "Se o console travar, segure POWER até desligar e repita a partir do Modo de "
            "Segurança.",
            *_STEPS_INSTALL_B9S,
            _STEP_REBOOT,
            *_STEPS_LUMA_CONFIG,
            *_STEPS_PROXY_OFF,
            *_STEPS_FINISH,
        ],
        "warnings": [
            "O proxy é obrigatório. Sem ele, o Modo de Segurança instala uma atualização "
            "de verdade no console.",
            _PROXY_NO_UPDATE,
            _RED_TEXT,
            "Desfaça o proxy no final.",
            _WARN_LUMA_LED,
        ],
    },
    "skaterhax": {
        "id": "skaterhax",
        "title": "super-skaterhax",
        "summary": (
            "Uma página no navegador abre o Homebrew Launcher, e dele o instalador. Só "
            "para New 3DS, New 3DS XL e New 2DS XL, versões 11.15 em diante."
        ),
        "automated": True,
        "guide_url": GUIDE_BASE + "installing-boot9strap-(super-skaterhax)",
        "requirements": [
            "New 3DS, New 3DS XL ou New 2DS XL, USA ou EUR (11.15 a 11.17) ou KOR (11.15 "
            "a 11.16).",
            "Wi-Fi configurado no console.",
            _REQ_FAT32,
            _REQ_BATTERY,
        ],
        "console_steps": [
            "Coloque o cartão preparado no 3DS e ligue o console.",
            "Abra Configurações do Console > Outras Configurações > Perfil > "
            "Configurações de Região. Console USA: escolha United States e depois Do Not "
            "Set. Console EUR: United Kingdom e depois Do Not Set. Console KOR: "
            "대한민국 e depois 설정하지 않음. Um aviso sobre perder recursos do Nintendo "
            "Network ID pode ser aceito.",
            "Em Data e Hora, acerte a data e a hora atuais e saia das configurações.",
            "Abra o Navegador de Internet, toque no ícone de três linhas > Settings, "
            "role até Reset Save Data e confirme Clear All > Clear > OK. O navegador "
            "fecha.",
            "Abra o navegador de novo e toque em Next > Google > OK > OK.",
            "Na barra de endereço, digite https://skater.686178.xyz/go/super (USA e EUR) "
            "ou https://skater.686178.xyz/go/korea (KOR) e abra. Aparece o texto GO GO!; "
            "ainda não toque nele.",
            "No ícone de três linhas, toque em Add to Bookmarks. Abra o ícone de novo e "
            "escolha Settings > Delete Cookies > Yes.",
            "Aperte HOME e reabra o navegador em seguida. Espere a página carregar por "
            "completo e toque em GO GO!.",
            "Espere carregar outra vez e aperte A para fechar o aviso. O Homebrew "
            "Launcher deve abrir.",
            "No Homebrew Launcher, abra o nimdsphax. Se der certo, o SafeB9SInstaller "
            "abre. Se a tela ficar vermelha ou verde e travar, segure POWER até desligar "
            "e repita desde o navegador.",
            *_STEPS_INSTALL_B9S,
            _STEP_REBOOT,
            *_STEPS_LUMA_CONFIG,
            "Volte as configurações de região ao que eram antes.",
            *_STEPS_FINISH,
        ],
        "warnings": [
            "Este método pode falhar aleatoriamente em alguns consoles. Caixa branca \"Error "
            "has occurred\": troque o idioma do console (no KOR, abra e feche as "
            "configurações) e tente de novo, até dez vezes. Depois da quinta falha, "
            "revise região, data e hora. Depois da décima, use o MSET9.",
            "Tela preta com \"An error has occurred\": os arquivos não estão na raiz do "
            "cartão; prepare o cartão de novo.",
            "Tela amarela: falha aleatória ao abrir o Homebrew Launcher; segure POWER até "
            "desligar e repita.",
            "Se a página mostrar só a palavra \"Text\", o console é um modelo antigo "
            "(Old) e este método não funciona nele.",
            _RED_TEXT,
            _WARN_LUMA_LED,
        ],
    },
    "mset9": {
        "id": "mset9",
        "title": "MSET9",
        "summary": (
            "Método do guia oficial para qualquer modelo e região nas versões 11.4 a "
            "11.17. O app não faz este processo."
        ),
        "automated": False,
        "guide_url": GUIDE_BASE + "installing-boot9strap-(mset9)",
        "requirements": [
            "Console na versão 11.4.0 a 11.17.0.",
            "Computador ou celular com o MSET9 baixado pelo guia oficial.",
            _REQ_FAT32,
            _REQ_BATTERY,
        ],
        "console_steps": [
            "Abra o guia oficial, escolha o sistema do aparelho que você vai usar e siga "
            "a página até o fim, inclusive a remoção do MSET9.",
            "Com o Luma3DS funcionando e o MSET9 removido, volte ao app para preparar a "
            "finalização.",
        ],
        "warnings": [
            "O MSET9 renomeia pastas dentro de \"Nintendo 3DS\". Não mexa nessas pastas "
            "nem use este cartão em outra operação do app até removê-lo pelo guia.",
            _RED_TEXT,
        ],
    },
}

# Ordem de verificação do selecting.js.
_SELECT_ORDER = ("soundhax", "ssloth", "safecerthax", "skaterhax", "mset9")


# --- Versão -------------------------------------------------------------------


def parse_version(text: Any) -> Optional[dict[str, Any]]:
    """Lê "Ver. 11.17.0-50U" (o "Ver." é opcional). None se não for uma versão.

    ``custom_prefix`` é True quando o texto antes do número não é "Ver.": o
    Luma3DS troca esse prefixo (ex.: "Sys."), então o console já tem CFW.
    """
    if not isinstance(text, str) or len(text) > _MAX_VERSION_TEXT:
        return None
    m = _VERSION_RE.match(text)
    if not m:
        return None
    region = m.group("region").upper()
    if region not in REGION_LABELS:
        return None
    major, minor, patch, nver = (
        int(m.group(k)) for k in ("major", "minor", "patch", "nver")
    )
    prefix = (m.group("prefix") or "").strip()
    return {
        "major": major,
        "minor": minor,
        "patch": patch,
        "nver": nver,
        "region": region,
        "label": f"{major}.{minor}.{patch}-{nver}{region}",
        "custom_prefix": prefix.rstrip(". ").lower() not in ("", "ver"),
    }


def version_problem(version: dict[str, Any], model: str) -> Optional[str]:
    """Motivo (pt-BR) pelo qual a versão não existe para o modelo, ou None."""
    major, minor, region = version["major"], version["minor"], version["region"]
    if model == MODEL_NEW and region in ("C", "T"):
        return (
            "Não existe modelo New para a China continental nem para Taiwan. Confira o "
            "modelo e a letra da região."
        )
    if major == 11 and minor == 17 and region in ("K", "C", "T"):
        return "A versão 11.17 não existe nessa região. Confira o número no console."
    last = max(_MAX_MINOR)
    if major > last:
        return (
            f"A versão {major}.{minor} não existe: o app conhece as versões até a "
            f"{last}.{_MAX_MINOR[last]}. Confira o número em Configurações do Console."
        )
    max_minor = _MAX_MINOR.get(major)
    if max_minor is not None and minor > max_minor:
        return (
            f"A versão {major}.{minor} não existe. Confira o número em Configurações do "
            "Console."
        )
    return None


def nver_mismatch(version: dict[str, Any]) -> bool:
    """True se o NVer foge da ordem das versões conhecidas na região.

    Sem tabela para a região, não há como saber e a resposta é False.
    """
    table = _NVER_BY_REGION.get(version["region"], {})
    here, nver = (version["major"], version["minor"]), version["nver"]
    older = [n for minor, n in table.items() if (11, minor) <= here]
    newer = [n for minor, n in table.items() if (11, minor) >= here]
    return bool(older and nver < max(older)) or bool(newer and nver > min(newer))


# --- Compatibilidade ----------------------------------------------------------


def soundhax_asset(version: dict[str, Any], model: str) -> Optional[str]:
    """Chave de cache do .m4a (soundhax-link.js), ou None se não houver arquivo."""
    region = version["region"]
    name = _REGION_FILE[region]
    major, minor = version["major"], version["minor"]
    if model == MODEL_NEW:
        return None if region in ("C", "T") else f"n3ds_soundhax_{name}_n3ds"
    if model != MODEL_OLD or major < 1:
        return None
    if major <= 2 and region in ("K", "C", "T"):
        return None
    if major == 1:
        suffix = "pre21"
    elif major == 2:
        # 2.1 com NVer abaixo de 4: o aplicativo de som ainda é o antigo.
        suffix = "pre21" if minor == 1 and version["nver"] < 4 else "v21_22"
    elif major in (3, 4):
        suffix = "v3_4"
    else:
        suffix = "post5"
    return f"n3ds_soundhax_{name}_o3ds_{suffix}"


def skaterhax_asset(version: dict[str, Any], model: str) -> Optional[str]:
    """Chave de cache do zip Super-skaterhax (skater-link.js), ou None."""
    if model != MODEL_NEW or version["major"] < 11:
        return None
    region, minor = version["region"], version["minor"]
    if region == "U":
        return "n3ds_skaterhax_usa_v1117" if minor == 17 else "n3ds_skaterhax_usa_pre17"
    if region == "K":
        return None if minor == 17 else "n3ds_skaterhax_kor_pre17"
    if region == "E":
        return "n3ds_skaterhax_eur_all"
    return None  # JPN: o navegador falha com o erro 032-0420


def _fits_soundhax(v: dict[str, Any], model: str) -> bool:
    in_range = v["major"] <= 10 or (v["major"] == 11 and v["minor"] <= 3)
    return in_range and soundhax_asset(v, model) is not None


def _fits_ssloth(v: dict[str, Any], model: str) -> bool:
    if v["major"] != 11:
        return False
    minor, nver = v["minor"], v["nver"]
    if v["region"] in ("U", "E"):
        return _SSLOTH_USA_EUR.get(minor) == nver
    if v["region"] == "K":
        if _SSLOTH_KOR_ANY.get(minor) == nver:
            return True
        return model == MODEL_NEW and _SSLOTH_KOR_NEW_ONLY.get(minor) == nver
    return False


def _fits_safecerthax(v: dict[str, Any], model: str) -> bool:
    return model == MODEL_OLD and (
        v["major"] <= 10 or (v["major"] == 11 and v["minor"] <= 14)
    )


def _fits_skaterhax(v: dict[str, Any], model: str) -> bool:
    return (
        v["major"] == 11 and v["minor"] >= 15 and skaterhax_asset(v, model) is not None
    )


def _fits_mset9(v: dict[str, Any], _model: str) -> bool:
    return v["major"] == 11 and v["minor"] >= 4


_FITS = {
    "soundhax": _fits_soundhax,
    "ssloth": _fits_ssloth,
    "safecerthax": _fits_safecerthax,
    "skaterhax": _fits_skaterhax,
    "mset9": _fits_mset9,
}


def method_fits(method: str, version: dict[str, Any], model: str) -> bool:
    """True se o método serve para o modelo e a versão (ntrboot serve para todos)."""
    if method == "ntrboot":
        return True
    check = _FITS.get(method)
    if check is None or model not in MODELS or version_problem(version, model):
        return False
    return check(version, model)


def select_method(version: dict[str, Any], model: str) -> Optional[str]:
    """Primeiro método que serve, na ordem do guia. Não considera o ntrboot."""
    for method in _SELECT_ORDER:
        if method_fits(method, version, model):
            return method
    return None


def _notes(v: dict[str, Any], model: str, chosen: Optional[str]) -> list[str]:
    notes: list[str] = []
    if nver_mismatch(v):
        notes.append(
            f"O número depois do hífen ({v['nver']}) não combina com a versão "
            f"{v['major']}.{v['minor']} nesta região. Confira os dois em Configurações do "
            "Console antes de continuar."
        )
    if model == MODEL_NEW and v["major"] < 8:
        notes.append(
            "Os modelos New saíram de fábrica com versões mais novas que esta. Confira "
            "o modelo e o número antes de continuar."
        )
    if (
        chosen in ("safecerthax", "mset9")
        and v["major"] == 11
        and 4 <= v["minor"] <= 13
        and v["region"] in ("U", "E", "K")
    ):
        notes.append(
            "O SSLoth-Browser não serve aqui: o número depois do hífen (NVer) não é o "
            "que ele exige para esta versão."
        )
    if chosen == "mset9" and model == MODEL_NEW and v["region"] == "J" and v["minor"] >= 15:
        notes.append(
            "Nos modelos New japoneses, o super-skaterhax não funciona (erro 032-0420 "
            "no navegador), por isso o guia indica o MSET9."
        )
    if chosen == "safecerthax" and v["major"] <= 2:
        notes.append("Não existe arquivo do Soundhax para esta região nesta versão.")
    if chosen == "safecerthax" and v["major"] == 11 and v["minor"] >= 4:
        notes.append(
            "Se os botões L e R não abrirem a câmera, use o MSET9 pelo guia oficial ou "
            "o ntrboot."
        )
    if chosen == "skaterhax":
        notes.append(
            "O super-skaterhax pode falhar várias vezes seguidas. O MSET9, pelo guia "
            "oficial, chega ao mesmo resultado."
        )
    if chosen is None:
        notes.append(
            "O guia não tem método sem flashcard para esta versão. O ntrboot com o "
            "DSPico serve para qualquer versão."
        )
    return notes


def _ntrboot_only(version: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Com o DSPico, o modelo e a versão não mudam o método."""
    return {
        "success": True,
        "already_cfw": False,
        "version": version,
        "primary": copy.deepcopy(METHODS["ntrboot"]),
        "alternatives": [],
        "notes": ["O ntrboot com o DSPico não depende do modelo nem da versão do sistema."],
    }


def recommend(model: str, version_text: str, has_dspico: bool) -> dict[str, Any]:
    """Recomendação de método (contrato de ``get_n3ds_recommendation``)."""
    dspico = has_dspico is True
    blank_model = model in ("", None)
    if model not in MODELS and not (dspico and blank_model):
        return {"success": False, "error": "Escolha o modelo do console: Old ou New."}
    if dspico and (version_text is None or not str(version_text).strip()):
        return _ntrboot_only(None)
    version = parse_version(version_text)
    if version is None:
        return {
            "success": False,
            "error": (
                "Versão não reconhecida. Copie o texto como aparece em Configurações do "
                "Console, por exemplo: Ver. 11.17.0-50U."
            ),
        }
    problem = version_problem(version, model)
    if problem:
        return {"success": False, "error": problem}

    already_cfw = bool(version.pop("custom_prefix"))
    result: dict[str, Any] = {
        "success": True,
        "already_cfw": already_cfw,
        "version": version,
        "primary": None,
        "alternatives": [],
        "notes": [],
    }
    if already_cfw:
        result["notes"] = [
            "O texto antes do número não é \"Ver.\": este console já tem um CFW "
            "instalado e não precisa de outro método. Para atualizar um CFW antigo, "
            "siga a página \"Checking for CFW\" do guia oficial."
        ]
        return result

    if blank_model:
        return _ntrboot_only(version)
    chosen = select_method(version, model)
    primary, other = ("ntrboot", chosen) if dspico else (chosen, "ntrboot")
    result["primary"] = copy.deepcopy(METHODS[primary]) if primary else None
    result["alternatives"] = [copy.deepcopy(METHODS[other])] if other else []
    result["notes"] = _notes(version, model, chosen)
    return result
