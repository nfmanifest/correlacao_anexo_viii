#!/usr/bin/env python3
"""Gera o JSON de consulta do Anexo VIII a partir das planilhas oficiais.

Entradas (pasta fontes/):
  AnexoVIII-CorrelacaoItemNBSIndOpCClassTrib_IBSCBS_V*.xlsx
  TabelaClassificacaoTributaria_IBSCBS.xlsx

Saída:
  ../web/data/anexo8.json

Uso:
  python3 gerar.py             gera o JSON
  python3 gerar.py --validar   gera e imprime a conferência de integridade
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import sys
import unicodedata
from pathlib import Path

import openpyxl

RAIZ = Path(__file__).resolve().parent
FONTES = RAIZ / "fontes"
REFERENCIAS = RAIZ / "referencias"
SAIDA = RAIZ.parent / "web" / "data" / "anexo8.json"

ABA_CORRELACAO = "tabela geral"
# A aba da regra do grupo 10 mudou de nome entre a v1.01.00 e a v1.02.00.
ABAS_REGRA = ("REGRA OP NÃO ONE_EXT", "REGRA inc. X")

# Colunas de indicador por documento na tabela de classificação tributária:
# o código só pode ser usado nos modelos marcados com 1.
DOCUMENTOS = {
    25: "NF-e ABI", 26: "NF-e", 27: "NFC-e", 28: "CT-e", 29: "CT-e OS", 30: "BP-e",
    31: "BP-e TA", 32: "BP-e TM", 33: "NF3e", 34: "NFS-e", 35: "NFS-e Via", 36: "NFCom",
    37: "NFAg", 38: "NFGas", 39: "DeRE", 40: "DIR", 41: "DUIMP",
}

# Grafias que a planilha usa para o mesmo local de incidência. "local da prestação"
# sozinho fica à parte de propósito: na v1.02.00 ele aparece em 7 linhas de um indOp
# cujas outras 54 trazem "local da entrega ou retirada do bem", e colapsar os dois
# esconderia a divergência em vez de registrá-la.
LOCAL_CANONICO = {
    "local da entrega ou da disponibilizacao": "Local da entrega ou da disponibilização",
    "local da entrega ou disponibilizacao": "Local da entrega ou da disponibilização",
    "local da entrega ou retirada do bem": "Local da entrega ou retirada do bem",
    "domicilio principal do adquirente (estabelecimento matriz)": "Domicílio principal do adquirente (matriz)",
    "domicilio principal do adquirente": "Domicílio principal do adquirente",
    "local do imovel": "Local do imóvel",
    "local da prestacao": "Local da prestação",
    "local da prestacao no estabelecimento do fornecedor (prestador)": "Local da prestação, no estabelecimento do prestador",
    "local da prestacao diverso do estabelecimento do fornecedor": "Local da prestação, fora do estabelecimento do prestador",
    "local da prestacao (porto)": "Local da prestação (porto)",
    "local do evento": "Local do evento",
    "local evento": "Local do evento",
    "local do inicio do transporte": "Local do início do transporte",
    "local de inicio do transporte": "Local do início do transporte",
    "via explorada": "Via explorada",
    "local do estabelecimento principal do fornecedor (gas natural)": "Local do estabelecimento principal do fornecedor (gás natural)",
    "local do estabelecimento principal do adquirente (gas natural)": "Local do estabelecimento principal do adquirente (gás natural)",
}

# Conectivos que voltam para minúscula ao normalizar a caixa das descrições.
MINUSCULAS = {
    "e", "de", "da", "do", "das", "dos", "em", "ou", "por", "para", "a", "o", "as", "os",
    "na", "no", "nas", "nos", "com", "sem", "à", "às", "ao", "aos", "um", "uma", "que",
    "pela", "pelo", "sob", "entre",
}
PRESERVAR = {"Lei", "Complementar", "Brasil", "Prouni", "União", "Distrito", "Federal"}


def sem_acento(texto: str) -> str:
    return unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode().lower()


def caixa_de_sentenca(texto: str) -> str:
    """A planilha grava as descrições de item em Title Case. A LC 116 usa caixa de sentença."""

    def parte(pedaco: str) -> str:
        nucleo = re.sub(r"^[^\wÀ-ÿ]+|[^\wÀ-ÿ]+$", "", pedaco)
        if len(nucleo) >= 2 and nucleo.isupper():
            return pedaco  # siglas: ISSQN, IBS, CBS
        if any(c.isdigit() for c in nucleo):
            return pedaco
        if nucleo in PRESERVAR:
            return pedaco
        if len(nucleo) >= 2 and nucleo[1:] != nucleo[1:].lower():
            return pedaco  # IaaS, PaaS, SaaS
        return pedaco.lower()

    saida, inicio = [], True
    for token in re.split(r"(\s+)", texto):
        if not token.strip():
            saida.append(token)
            continue
        if inicio:
            saida.append(token)
        else:
            saida.append("-".join("/".join(parte(x) for x in seg.split("/")) for seg in token.split("-")))
        inicio = bool(re.search(r"[.:;]\s*$", token))
    resultado = "".join(saida).strip()
    return resultado[0].upper() + resultado[1:] if resultado else resultado


def codigo(valor, largura: int) -> str | None:
    """Códigos gravados como número perdem o zero à esquerda. Devolve sempre texto."""
    if valor is None:
        return None
    if isinstance(valor, float) and valor == int(valor):
        valor = int(valor)
    texto = str(valor).strip()
    if not texto:
        return None
    if re.fullmatch(r"\d+\.0", texto):
        texto = texto[:-2]
    return texto.zfill(largura) if texto.isdigit() else texto


def texto_limpo(valor) -> str:
    return re.sub(r"\s+", " ", str(valor or "")).strip()


def corrigir_mojibake(valor):
    """A tabela de classificação tributária vem com latin-1 lido como utf-8 em algumas colunas."""
    if not isinstance(valor, str):
        return valor
    if any(c in valor for c in ("Ã", "Â")):
        try:
            return valor.encode("latin-1", "ignore").decode("utf-8", "ignore")
        except (UnicodeDecodeError, UnicodeEncodeError):
            return valor
    return valor


def achar_fonte(padrao: str) -> Path:
    encontrados = sorted(FONTES.glob(padrao))
    if not encontrados:
        sys.exit(f"Arquivo não encontrado em {FONTES}: {padrao}")
    return encontrados[-1]


def _desmesclar(aba, colunas: int) -> list[list]:
    grade = [[None] * (colunas + 1)]
    grade += [[None] + [aba.cell(l, c).value for c in range(1, colunas + 1)] for l in range(1, aba.max_row + 1)]
    for faixa in aba.merged_cells.ranges:
        if faixa.min_col > colunas:
            continue
        topo = aba.cell(faixa.min_row, faixa.min_col).value
        for l in range(faixa.min_row, faixa.max_row + 1):
            for c in range(faixa.min_col, min(faixa.max_col, colunas) + 1):
                grade[l][c] = topo
    return grade


def ler_correlacao(caminho: Path) -> tuple[list[dict], int]:
    """Desfaz as mesclagens: cada linha passa a valer sozinha.

    A v1.02.00 trocou as colunas E e F: onde havia "PS ONEROSA?" e "ADQ EXTERIOR?"
    agora há o código e a descrição do enquadramento no Simples Nacional.
    Devolve também quantas linhas da área usada estavam inteiramente vazias.
    """
    aba = openpyxl.load_workbook(caminho)[ABA_CORRELACAO]
    grade = _desmesclar(aba, 10)

    linhas, fantasmas = [], 0
    for numero in range(2, aba.max_row + 1):
        g = grade[numero]
        if not any(g[1:11]):
            fantasmas += 1
            continue
        local_bruto = texto_limpo(g[8])
        linhas.append(
            {
                "linha": numero,
                "item": codigo(g[1], 0),
                "item_desc": caixa_de_sentenca(texto_limpo(g[2])),
                "nbs": texto_limpo(g[3]) or None,
                "nbs_desc": texto_limpo(g[4]),
                "ativ_sn": codigo(g[5], 0),
                "ativ_sn_desc": texto_limpo(g[6]),
                "indop": codigo(g[7], 6),
                "local_bruto": local_bruto or None,
                "local": LOCAL_CANONICO.get(sem_acento(local_bruto)) if local_bruto else None,
                "cclass": codigo(g[9], 6),
                "cclass_nome": texto_limpo(g[10]) or None,
            }
        )
    return linhas, fantasmas


def ler_regra_grupo_10(caminho: Path) -> dict[str, list[str]]:
    """A matriz do grupo 10: prestação onerosa x adquirente no exterior.

    O conteúdo é o mesmo nas duas versões, mas a v1.02.00 renomeou a aba e inseriu
    uma linha de título, então a matriz é localizada pela célula "SIM" em vez de por
    posição fixa.
    """
    planilha = openpyxl.load_workbook(caminho)
    aba = next((planilha[n] for n in ABAS_REGRA if n in planilha.sheetnames), None)
    if aba is None:
        return {}
    grade = _desmesclar(aba, 6)
    base = next((l for l in range(1, aba.max_row + 1) if texto_limpo(grade[l][1]).upper() == "SIM"), None)
    if base is None:
        return {}
    familias = {}
    for deslocamento in range(3):
        linha = grade[base + deslocamento]
        onerosa_pais = codigo(linha[2], 6)
        if onerosa_pais:
            familias[onerosa_pais] = [onerosa_pais, codigo(linha[3], 6), codigo(linha[5], 6)]
    return familias


def ler_classificacao(caminho: Path) -> dict[str, dict]:
    """Lê a tabela oficial de classificação tributária do IBS e da CBS.

    Além do CST e do tratamento, traz os indicadores por documento fiscal — um
    cClassTrib só vale nos modelos marcados com 1 —, os percentuais de redução de
    IBS e CBS e as datas de vigência.
    """
    planilha = openpyxl.load_workbook(caminho, data_only=True)
    nome_aba = next((n for n in planilha.sheetnames if n.lower().startswith("cclass")), planilha.sheetnames[0])
    aba = planilha[nome_aba]

    def pct(valor):
        try:
            return int(float(valor))
        except (TypeError, ValueError):
            return 0

    tabela = {}
    for numero in range(2, aba.max_row + 1):
        chave = codigo(aba.cell(numero, 3).value, 6)
        if not chave:
            continue
        documentos = [
            rotulo for coluna, rotulo in DOCUMENTOS.items()
            if str(aba.cell(numero, coluna).value or "").strip() == "1"
        ]
        fim = aba.cell(numero, 23).value
        tabela[chave] = {
            "cst": codigo(aba.cell(numero, 1).value, 3),
            "tratamento": texto_limpo(aba.cell(numero, 2).value),
            "nome": texto_limpo(aba.cell(numero, 4).value),
            "artigo": texto_limpo(aba.cell(numero, 7).value) or None,
            "documentos": documentos,
            "nfse": "NFS-e" in documentos,
            "red_ibs": pct(aba.cell(numero, 11).value),
            "red_cbs": pct(aba.cell(numero, 12).value),
            "fim_vigencia": str(fim)[:10] if fim else None,
        }
    return tabela


def montar_rotas(linhas: list[dict]) -> dict[str, list[dict]]:
    """Agrupa os NBS de um subitem que compartilham exatamente os mesmos ramos.

    É o que as mesclagens da planilha tentam expressar. Um ramo é um indOp com os
    cClassTrib que ele admite e o enquadramento no Simples; o enquadramento entra na
    assinatura porque em 10 pares (subitem, NBS) ele varia dentro do próprio par.
    Um NBS sem código entra pela descrição, prefixada com '§'.
    """
    por_item = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(set)))
    for linha in linhas:
        chave_nbs = linha["nbs"] or ("§" + linha["nbs_desc"])
        ramo = (linha["indop"] or "", linha["ativ_sn"] or "")
        por_item[linha["item"]][chave_nbs][ramo].add(linha["cclass"])

    rotas = {}
    for item, por_nbs in por_item.items():
        assinaturas = collections.defaultdict(list)
        for nbs, ramos in por_nbs.items():
            assinatura = tuple(
                sorted((indop, sn, tuple(sorted(c for c in cc if c))) for (indop, sn), cc in ramos.items())
            )
            assinaturas[assinatura].append(nbs)
        lista = [
            {
                "nbs": sorted(nbs),
                "r": [{"i": indop or None, "sn": sn or None, "c": list(cc)} for indop, sn, cc in assinatura],
            }
            for assinatura, nbs in assinaturas.items()
        ]
        lista.sort(key=lambda r: (-len(r["nbs"]), r["nbs"][0]))
        rotas[item] = lista
    return rotas


def conferir(linhas, classificacao, fantasmas) -> list[str]:
    avisos = []

    sem_nbs = [l["linha"] for l in linhas if not l["nbs"]]
    if sem_nbs:
        avisos.append(f"{len(sem_nbs)} linhas com descrição mas sem código NBS: {sem_nbs}")

    sem_correlacao = [l["linha"] for l in linhas if not l["indop"] and not l["cclass"]]
    if sem_correlacao:
        avisos.append(f"{len(sem_correlacao)} linhas sem indOp e sem cClassTrib: {sem_correlacao}")

    sem_sn = [l["linha"] for l in linhas if not l["ativ_sn"]]
    if sem_sn:
        avisos.append(f"{len(sem_sn)} linhas sem COD_ATIV_SN: {sem_sn}")

    desconhecido = sorted({l["local_bruto"] for l in linhas if l["local_bruto"] and not l["local"]})
    if desconhecido:
        avisos.append(f"grafias de local de incidência não mapeadas em LOCAL_CANONICO: {desconhecido}")

    # O mesmo indOp apontando para dois locais muda o município de incidência.
    locais = collections.defaultdict(collections.Counter)
    for linha in linhas:
        if linha["indop"] and linha["local"]:
            locais[linha["indop"]][linha["local"]] += 1
    for indop in sorted(locais):
        if len(locais[indop]) > 1:
            detalhe = ", ".join(f"{n}x {l!r}" for l, n in locais[indop].most_common())
            minoria = locais[indop].most_common()[-1][0]
            onde = [l["linha"] for l in linhas if l["indop"] == indop and l["local"] == minoria]
            avisos.append(f"indOp {indop} aponta para mais de um local: {detalhe}\n    minoria nas linhas {onde}")

    # O cAtvSN da DPS admite 7 a 14 e 90; "IMP" não pertence a esse domínio.
    fora = collections.Counter(
        l["ativ_sn"] for l in linhas if l["ativ_sn"] and not re.fullmatch(r"\d+", l["ativ_sn"])
    )
    if fora:
        avisos.append(f"COD_ATIV_SN com valor não numérico (fora do domínio do cAtvSN): {dict(fora)}")

    usados = {l["cclass"] for l in linhas if l["cclass"]}

    # O Anexo VIII é a correlação da NFS-e, então todo cClassTrib que ele aponta
    # precisa ser aceito nesse modelo pela tabela de classificação tributária.
    for cc in sorted(usados & set(classificacao)):
        ficha = classificacao[cc]
        if not ficha["nfse"]:
            onde = sorted({l["item"] for l in linhas if l["cclass"] == cc})
            aceitos = ", ".join(ficha["documentos"]) or "nenhum documento"
            avisos.append(
                f"cClassTrib {cc} não é aceito em NFS-e, mas o anexo o usa nos subitens {onde}"
                f"\n    aceito em: {aceitos}  ({ficha['nome'][:70]})"
            )
        if ficha["fim_vigencia"]:
            avisos.append(f"cClassTrib {cc} tem vigência encerrada em {ficha['fim_vigencia']} e o anexo ainda o usa")

    ausentes = sorted(usados - set(classificacao))
    if ausentes:
        avisos.append(f"cClassTrib que não existem na tabela oficial: {ausentes}")

    for cc in sorted({l["cclass"] for l in linhas if l["cclass"]} & set(classificacao)):
        do_anexo = next(l["cclass_nome"] for l in linhas if l["cclass"] == cc)
        oficial = classificacao[cc]["nome"]
        a, b = sem_acento(do_anexo or ""), sem_acento(oficial)
        # Um texto que é prefixo do outro é forma curta ou referência legal a mais,
        # não contradição. Só divergem quando nenhum contém o começo do outro.
        if a == b or a.startswith(b) or b.startswith(a):
            continue
        if True:
            avisos.append(
                f"cClassTrib {cc}: nome do Anexo VIII difere do oficial"
                f"\n    anexo:   {do_anexo}\n    oficial: {oficial}"
            )

    repetidas = collections.Counter((l["item"], l["nbs"], l["indop"], l["cclass"]) for l in linhas)
    quais = [k for k, n in repetidas.items() if n > 1]
    if quais:
        total = sum(repetidas[k] - 1 for k in quais)
        avisos.append(f"{total} linhas são repetição exata de outra, em {len(quais)} tuplas")

    if fantasmas:
        avisos.append(f"{fantasmas} linhas vazias na área usada da planilha (inflam contagens por max_row)")

    return avisos


def main() -> None:
    argumentos = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    argumentos.add_argument("--validar", action="store_true", help="imprime a conferência de integridade")
    opcoes = argumentos.parse_args()

    fonte_anexo = achar_fonte("AnexoVIII-*.xlsx")
    fonte_classificacao = achar_fonte("*cClassTrib*.xlsx")
    versao = re.search(r"_V(\d+\.\d+\.\d+)", fonte_anexo.name)

    linhas, fantasmas = ler_correlacao(fonte_anexo)
    regra10 = ler_regra_grupo_10(fonte_anexo)
    classificacao = ler_classificacao(fonte_classificacao)
    grupos = json.loads((REFERENCIAS / "grupos-lc116.json").read_text(encoding="utf-8"))["grupos"]
    correcoes = json.loads((REFERENCIAS / "correcoes-cclasstrib.json").read_text(encoding="utf-8"))["correcoes"]

    indop_locais = collections.defaultdict(collections.Counter)
    indop_local, cclass_nome, itens, nbs, ativ_sn = {}, {}, {}, {}, {}
    for linha in linhas:
        if linha["indop"] and linha["local"]:
            indop_locais[linha["indop"]][linha["local"]] += 1
            indop_local.setdefault(linha["indop"], linha["local"])
        if linha["cclass"]:
            cclass_nome.setdefault(linha["cclass"], linha["cclass_nome"])
        if linha["ativ_sn"]:
            ativ_sn.setdefault(linha["ativ_sn"], linha["ativ_sn_desc"])
        itens.setdefault(linha["item"], linha["item_desc"])
        if linha["nbs"]:
            nbs.setdefault(linha["nbs"], linha["nbs_desc"])

    volume = collections.Counter(l["cclass"] for l in linhas if l["cclass"])

    def registro_cc(chave, nome_padrao):
        oficial = classificacao.get(chave, {})
        reg = {
            "n": nome_padrao or oficial.get("nome") or chave,
            "cst": oficial.get("cst"),
            "dcst": oficial.get("tratamento"),
            "art": oficial.get("artigo"),
            "docs": oficial.get("documentos", []),
            "nfse": 1 if oficial.get("nfse") else 0,
        }
        if oficial.get("red_ibs") or oficial.get("red_cbs"):
            reg["red"] = [oficial["red_ibs"], oficial["red_cbs"]]
        if oficial.get("fim_vigencia"):
            reg["fim"] = oficial["fim_vigencia"]
        if chave in correcoes:
            reg["n"] = correcoes[chave]["nome"]
            reg["div"] = correcoes[chave]["nota"]
        return reg

    # Os usados nesta correlação, com o volume de linhas.
    cclass = {c: {**registro_cc(c, nome), "q": volume[c]} for c, nome in cclass_nome.items()}

    # A tabela completa da reforma, usada ou não nesta correlação.
    cclass_todos = {
        c: {**registro_cc(c, classificacao[c]["nome"]), "u": 1 if c in cclass else 0}
        for c in sorted(classificacao)
    }

    rotas = montar_rotas(linhas)
    usados = sorted({item.split(".")[0] for item in rotas})
    por_grupo = collections.Counter(item.split(".")[0] for item in rotas)

    dados = {
        "meta": {
            "versao": f"v{versao.group(1)}" if versao else "desconhecida",
            "linhas": len(linhas),
            "subitens": len(itens),
            "nbs": len(nbs),
            "indop": len(indop_local),
            "cclass": len(cclass),
            "cclassTodos": len(cclass_todos),
            "rotas": sum(len(r) for r in rotas.values()),
            "fonte_anexo": fonte_anexo.name,
            "fonte_cc": fonte_classificacao.name,
        },
        "itens": itens,
        "nbs": nbs,
        # Quando a origem traz mais de um local para o mesmo indOp, 'l' é o
        # majoritário e 'alt' guarda os demais, com a contagem de linhas.
        "indop": {
            k: {
                "l": indop_locais[k].most_common(1)[0][0],
                "q": sum(indop_locais[k].values()),
                **({"alt": indop_locais[k].most_common()[1:]} if len(indop_locais[k]) > 1 else {}),
            }
            for k in indop_local
        },
        "cclass": cclass,
        "cclassTodos": cclass_todos,
        "ativSN": ativ_sn,
        "regra10": regra10,
        "locais": dict(collections.Counter(l["local"] for l in linhas if l["local"])),
        "grupos": {g: grupos.get(g, "Item " + g) for g in usados},
        "grupoN": {g: por_grupo[g] for g in usados},
        "rotas": rotas,
    }

    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    SAIDA.write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    m = dados["meta"]
    print(f"{SAIDA.relative_to(RAIZ.parent)} — {SAIDA.stat().st_size // 1024} KB")
    print(f"  {m['versao']} · {m['linhas']} linhas · {m['subitens']} subitens · {m['nbs']} NBS")
    print(f"  {m['indop']} indOp · {m['cclass']} cClassTrib usados de {m['cclassTodos']} · {m['rotas']} rotas")
    print(f"  {len(ativ_sn)} códigos de atividade do Simples · {len(regra10)} famílias na regra do grupo 10")

    if opcoes.validar:
        avisos = conferir(linhas, classificacao, fantasmas)
        print(f"\nConferência — {len(avisos)} ponto(s) de atenção")
        for aviso in avisos:
            print(f"  · {aviso}")


if __name__ == "__main__":
    main()
