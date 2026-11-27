# Correlação NFS

Ferramenta de consulta para o atendimento fiscal. O primeiro módulo organiza a correlação
do Anexo VIII: partindo do subitem da lista de serviços da LC 116/2003, mostra os NBS, o
indOp que define onde o imposto incide e o cClassTrib que define como ele é tributado — com
o CST e o artigo da LC 214/2025 de cada classificação.

As 1.611 linhas do Anexo VIII se resolvem em **302 rotas** de correlação. É essa a leitura
que a página oferece: em vez da planilha com mesclagem vertical, um fluxo por subitem com as
caixas ligadas.

## Abrir

A página é estática e não tem dependências. Como ela busca os dados por `fetch`, precisa ser
servida por HTTP — abrir o arquivo direto pelo `file://` não funciona.

```bash
cd web
python3 -m http.server 8000
# http://localhost:8000
```

Se não houver onde hospedar, use a versão de arquivo único em `dist/correlacao-nfs.html`:
ela tem CSS, script e dados embutidos e abre com duplo clique, direto do disco ou de uma
pasta de rede, sem servidor nenhum.

## Publicar

### GitHub Pages

O workflow `.github/workflows/pages.yml` publica a pasta `web/` a cada push na `main`. Para
ligá-lo, vá em **Settings → Pages** e escolha **Source: GitHub Actions** — uma vez só. O
modo "deploy from a branch" não serve aqui: ele só aceita a raiz do repositório ou `/docs`,
e é por isso que a publicação passa pelo workflow.

Num repositório privado, o Pages exige plano pago. No plano gratuito, ou o repositório vira
público, ou a publicação vai para outro host.

### Outro host estático

Netlify, Vercel e Cloudflare Pages funcionam com repositório privado no plano gratuito.
Conecte o repositório e configure:

| Campo | Valor |
| --- | --- |
| Comando de build | *(vazio)* |
| Diretório publicado | `web` |

Não há dependências nem etapa de build: o conteúdo de `web/` é o site.

### Rede interna

A pasta `web/` servida por qualquer coisa que fale HTTP resolve — `python3 -m http.server`,
nginx, IIS, um bucket S3 com acesso restrito. Como é tudo estático, não há backend para
manter nem dado que saia do navegador de quem consulta.

### Arquivo único

```bash
cd build && python3 empacotar.py
```

Escreve `dist/correlacao-nfs.html` com tudo embutido. É a via mais curta para colocar a
consulta na mão do atendimento: anexar o arquivo, pôr numa pasta compartilhada ou na
intranet. Regenere depois de cada atualização dos dados.

## Estrutura

```
web/                      a página; é só isso que precisa ir para produção
  index.html
  app.css
  app.js
  data/anexo8.json        dados gerados, versionados
dist/
  correlacao-nfs.html     a mesma página em arquivo único, para uso sem servidor
build/
  gerar.py                lê as planilhas oficiais e escreve web/data/anexo8.json
  empacotar.py            gera dist/correlacao-nfs.html a partir de web/
  fontes/                 planilhas oficiais, versionadas
  referencias/
    grupos-lc116.json     os 41 cabeçalhos da lista de serviços
    correcoes-cclasstrib.json  correções de rótulo conferidas na tabela oficial
```

## Atualizar quando sair uma versão nova

```bash
pip install -r requirements.txt
# coloque a planilha nova em build/fontes/, sem apagar a antiga
cd build
python3 gerar.py --validar
```

Depois, se usar a versão de arquivo único, rode `python3 empacotar.py`.

O gerador localiza as planilhas por padrão de nome e usa a de versão mais alta, então basta
acrescentar a nova sem apagar a antiga — o `git diff` de `web/data/anexo8.json` passa a
mostrar exatamente o que mudou na correlação. Ele reescreve o JSON e, com `--validar`,
imprime a conferência de integridade. A página lê a versão, as contagens e o
nome das fontes do próprio JSON, então o cabeçalho e o rodapé se atualizam sozinhos.

O que o gerador faz com a planilha:

- desfaz as 2.258 mesclagens, deixando cada linha completa e independente;
- grava todo código como texto de seis dígitos, preservando o zero à esquerda;
- unifica as grafias do local de incidência (`local do evento`, `local do Evento` e
  `local evento` são o mesmo);
- normaliza a caixa das descrições de item, que a planilha grava em Title Case;
- agrupa em rotas os NBS de um subitem que compartilham os mesmos ramos indOp → cClassTrib;
- cruza cada cClassTrib com a tabela oficial para trazer CST, tratamento, artigo da LC 214/2025,
  percentuais de redução de IBS e CBS e os modelos de documento que aceitam o código;
- confere se todo cClassTrib que a correlação usa é aceito em NFS-e pela tabela oficial;
- publica a tabela de classificação tributária inteira, não só os códigos que a correlação usa.

Nenhum dado é inventado. As lacunas da planilha continuam lacunas e aparecem marcadas em
vermelho no fluxo.

## O que conferir antes de confiar na resposta

A conferência das 1.611 linhas da v1.02.00 contra a tabela oficial de classificação tributária
apontou o seguinte. Rode `python3 gerar.py --validar` para reproduzir.

| | |
| --- | --- |
| **indOp com dois locais** | O `030101` traz "no estabelecimento do prestador" em 111 linhas e "fora do estabelecimento" em 3 (L180, L182, L184). O `070101` traz "local da entrega ou retirada do bem" em 54 e "local da prestação" em 7 (L1061 e L1368–L1373). O campo decide o município de incidência, então a divergência é material. Não existia na v1.01.00. |
| **`COD_ATIV_SN` fora do domínio** | 82 linhas trazem o texto `IMP` numa coluna de código. O campo `cAtvSN` da DPS aceita 7 a 14 e 90, então esse valor não pode ser transportado como está. |
| **cClassTrib sem validade em NFS-e** | O `011001` (planos de assistência funerária, subitem 25.03) e o `011005` (planos de saúde de animais domésticos, subitem 05.09) só são aceitos em **DeRE** pela tabela oficial. O Anexo VIII, que é a correlação da NFS-e, os aponta mesmo assim. São os dois casos que a imprensa especializada noticiou. |
| **cClassTrib 200039** | O anexo traz uma redação mais estreita que a oficial — restrita a serviços e ao licenciamento ou cessão de direitos, quando a tabela fala em bens e serviços de produções artísticas, culturais, de eventos, jornalísticas e audiovisuais. Corrigido na geração. |
| **cClassTrib 200042** | A planilha o chama de "educação desportiva (art. 141. II)", que é o nome do 200041. O correto, pela tabela oficial, é "gestão e exploração do desporto". Corrigido na geração, via `correcoes-cclasstrib.json`. |
| **Subitem 99.01.01** | Única linha sem indOp, sem local e sem cClassTrib (L1421). Vem assim desde a v1.01.00. |
| **7 linhas redundantes** | Repetições exatas nos subitens 12.11, 17.19 e 39.01. |
| **50 linhas vazias** | A área usada da planilha vai até a linha 1662, mas os dados terminam na 1612. Contagens por `max_row` saem infladas; o gerador as descarta. |

O que melhorou em relação à v1.01.00: as 16 linhas com descrição e sem código NBS caíram para uma,
e os 32 cClassTrib usados constam todos da tabela oficial.

Vale lembrar que o Anexo VIII é publicado como trabalho em construção, sem regras de
validação vinculadas a ele em produção nem no piloto RTC. Sugestões de correção vão para
`atendimento.nfs-e@rfb.gov.br`, com "AnexoVIII" no título.

## Detalhe que confunde

`indOp` e Código de Tributação Nacional usam os mesmos seis dígitos e não são a mesma coisa.
`050101` é "local da prestação" como indOp e 5.01.01 como código de tributação nacional.

## Fontes

- Anexo VIII — Correlação Item × NBS × IndOp × cClassTrib (IBS/CBS), v1.02.00, de 26/10/2026
- Tabela de classificação tributária do IBS e da CBS — `Tabela IT 2025.002 v.1.71`, 173 códigos, do Portal Nacional da NF-e
- Nota Técnica SE/CGNFS-e nº 009/2026, de 4 de junho de 2026
- Cabeçalhos da lista de serviços: tabela de Código de Tributação Nacional

Todas em <https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica/rtc>.
