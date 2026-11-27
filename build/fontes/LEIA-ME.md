# Planilhas de origem

Os arquivos desta pasta são publicados pela Secretaria-Executiva do CGNFS-e e estão
versionados para que `gerar.py` rode sem download nenhum.

| Arquivo | O que é |
| --- | --- |
| `AnexoVIII-CorrelacaoItemNBSIndOpCClassTrib_IBSCBS_V1.02.00.xlsx` | A correlação em vigor, publicada em 26 de outubro de 2026. É a que o gerador usa. |
| `AnexoVIII-CorrelacaoItemNBSIndOpCClassTrib_IBSCBS_V1.01.00.xlsx` | A versão anterior, de 1º de abril de 2026, mantida para comparação. |
| `Tabela_IT_2025.002_v.1.71_-_cClassTrib.xlsx` | Os 173 cClassTrib com CST, tratamento, artigo da LC 214/2025, percentuais de redução, vigência e os indicadores por modelo de documento (NF-e, NFC-e, NFS-e, NFCom, DeRE…). Vem do Portal Nacional da **NF-e**, em Documentos → Diversos, não do portal da NFS-e. |

Origem do Anexo VIII: <https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica/rtc>
Origem da tabela de classificação tributária: <https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=%2FNJarYc9nus%3D>

## Quando sair uma versão nova

Baixe a planilha e coloque aqui **sem apagar a antiga**. O gerador localiza os arquivos por
padrão de nome e usa sempre o de versão mais alta, então o histórico do repositório passa a
guardar as duas — e o `git diff` do `web/data/anexo8.json` mostra exatamente o que mudou na
correlação.
