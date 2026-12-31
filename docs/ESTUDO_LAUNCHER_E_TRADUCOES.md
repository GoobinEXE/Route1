# Estudo: launcher com biblioteca própria e traduções por patch

Data: 27/12/2026. Método: leitura do código, das páginas públicas dos sites e da documentação oficial. Nenhuma ROM ou patch foi baixado, e nada foi testado com um NAS real.

## 1. Conclusão

| Caminho | Viabilidade | Recomendação |
|---|---|---|
| Baixar jogos do ROMs Português pelo app | Descartada pelo conteúdo distribuído | Não implementar |
| Biblioteca em pasta local ou NAS do usuário | Viável sem dependência nova | Implementar primeiro |
| Aplicar um patch de tradução escolhido pelo usuário | Viável, com ferramenta externa fixada por hash | Implementar em seguida |
| Catálogo de patches dentro do app | Tecnicamente viável, depende de permissões | Só após autorização e consulta jurídica |

## 2. ROMs Português

O site é um WordPress com API pública, feed RSS e sitemap. A ficha analisada traz plataforma, desenvolvedor, ano, gênero, tradutor e sinopse. Ela não informa hash nem a revisão exata da ROM usada como base.

O [FAQ](https://romsportugues.com/perguntas-frequentes/) explica que a equipe junta o arquivo do tradutor ao jogo e publica o pacote pronto. São jogos comerciais completos, e o estudo não encontrou indicação de licença das editoras. Os arquivos ficam em serviços de terceiros, e o FAQ reconhece que é quase impossível manter todos os links ativos.

O estudo não propõe integração com esses downloads, nem pedidos ao dono para facilitá-los: uma API melhor não resolve a falta de autorização. O `AGENTS.md` também exclui do produto os agregadores e as fontes predefinidas de ROMs comerciais. Um campo que aceitasse qualquer catálogo por URL levaria ao mesmo resultado, por isso as fontes propostas aqui são armazenamento do próprio usuário.

## 3. Biblioteca com NAS próprio

### 3.1 Fluxo da primeira versão

1. O sistema operacional conecta o NAS, e o usuário escolhe a pasta no app.
2. O app indexa os jogos e mostra busca, plataforma, tamanho e capa.
3. Os jogos escolhidos são copiados para uma área temporária no computador.
4. A importação existente (`import_roms` ou `import_dspico_games`) grava no cartão.

### 3.2 O que já existe e o que falta

A importação já recebe caminhos de arquivos e trata plataforma, saves, conflitos e arquivos compactados. A interface já tem lista virtualizada e seletor de pasta. Faltam o índice de pastas fora do cartão, o cadastro de fontes e a etapa de cópia temporária.

### 3.3 Problemas a resolver antes

- **Trava de escrita:** `_run_mount_op` segura o `OP_LOCK` durante toda a função, e a janela não fecha enquanto ele está preso. A cópia vinda da rede precisa terminar antes de a trava ser obtida.
- **Cancelamento:** `cancel_op` existe, mas `core/rom_manager.py`, `core/dspico.py` e `copy_fast` não verificam o pedido durante a importação.
- **Rede travada:** uma leitura em pasta montada não aceita timeout. A primeira versão lê a pasta em uma thread separada e desiste dela no cancelamento ou após 60 segundos sem progresso.
- **Privacidade:** `redact_path` e `redact_text` só ocultam a pasta do usuário. Nome do servidor, compartilhamento e usuário do NAS ainda apareceriam em logs.
- **Integridade:** `copy_fast` confere apenas o tamanho. A cópia vinda da rede deve usar SHA-256.

### 3.4 Conexão direta, em fases posteriores

| Opção | Licença | Avaliação |
|---|---|---|
| Pasta montada pelo sistema | Sem dependência | Escolha da primeira versão; a credencial fica no sistema |
| WebDAV | Sem dependência | Implementado com a biblioteca padrão do Python, só com HTTPS e só na rede local ou VPN |
| [SFTP (paramiko)](https://pypi.org/project/paramiko/) | LGPL-2.1 | Só com demanda; exige conferir a chave do servidor |
| [SMB (smbprotocol)](https://pypi.org/project/smbprotocol/) | MIT | Por último; a versão 1.18.0 exige Python 3.11, e o projeto aceita 3.10 |

A senha do WebDAV fica só na memória e é pedida de novo quando o app reabre. Para salvá-la, o caminho é o cofre do sistema por meio do [keyring](https://pypi.org/project/keyring/), nunca `prefs.json`. No macOS, a conexão direta à rede local exige [permissão específica](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy).

## 4. Traduções por patch

O usuário escolhe a própria cópia do jogo e o arquivo de tradução. O app confere a base, aplica o patch em um arquivo novo, confere o resultado quando houver hash e preserva o original.

| Formato | Verificação embutida | Decisão |
|---|---|---|
| [xdelta3](https://github.com/jmacd/xdelta) | Adler-32 por janela; BLAKE3 no modo *armor* | Primeira fase: cobre a maior parte do acervo de DS consultado |
| [BPS](https://github.com/Alcaro/Flips/blob/master/bps_spec.md) | CRC32 da base, do resultado e do patch | Primeira fase |
| UPS | CRC32 da base, do resultado e do patch | Segunda fase |
| IPS | Nenhuma | Segunda fase, com aviso; limite de 16 MB |

O patch é uma entrada não confiável. O xdelta3 roda em processo separado, com timeout e limite de tamanho; o BPS é lido em Python, com os mesmos limites de tamanho. Executáveis são recusados e a gravação passa por `.partial`. Um patch xdelta3 sem checksum não permite confirmar a base: o app aplica e avisa. Game code e revisão do cabeçalho ajudam a explicar uma base errada, mas a conferência depende do hash.

## 5. Pedidos a tradutores e donos de sites

O melhor primeiro contato é o [PO.B.R.E.](https://romhackers.org/). O site publica um [índice em JSON](https://romhackers.org/api/traducoes.json) com 1.473 registros, dos quais cerca de 44 são de Nintendo DS. O índice traz autor, grupo, versão e formato. O estudo não encontrou licença para o banco de dados, e alguns registros são de jogos já traduzidos, que teriam de ser excluídos.

O ROMs Português pode participar deste modelo se publicar patches separados, com permissão dos tradutores. Os pedidos, por prioridade:

1. Autorização escrita para listar e baixar os patches de forma automatizada, com regra de retirada.
2. Arquivo de patch avulso, sem jogo e sem executável.
3. SHA-256 da base exigida, do patch e do resultado.
4. Créditos, contato e licença definidos por cada tradutor.
5. URL estável, número de versão e histórico de mudanças.
6. Declaração de uso de IA e de revisão humana.

Manifesto proposto:

```json
{
  "schema": 1,
  "id": "grupo.jogo.pt-br",
  "version": "1.1.0",
  "language": "pt-BR",
  "system": "nds",
  "title": "Nome do jogo",
  "base": {"size": 0, "crc32": "", "sha256": "", "game_code": "XXXX", "revision": 0},
  "patch": {"format": "xdelta3", "url": "https://exemplo.org/patch", "size": 0, "sha256": ""},
  "result": {"size": 0, "sha256": ""},
  "credits": [{"name": "", "role": "tradução"}],
  "permission": {"license": "", "automated_download": true, "contact": ""},
  "ai_use": {"level": "none", "human_review": true},
  "status": "active"
}
```

## 6. Riscos jurídicos

Esta seção não é parecer jurídico. Um patch sem a ROM reduz o material de terceiros distribuído, mas não elimina o risco.

- **Brasil:** a [Lei 9.610/98](https://www.planalto.gov.br/ccivil_03/leis/l9610.htm), art. 29, exige autorização prévia para traduzir e adaptar. A [Lei 9.609/98](https://www.planalto.gov.br/ccivil_03/leis/l9609.htm), art. 6º, admite uma cópia de salvaguarda de exemplar legítimo e não menciona tradução.
- **Estados Unidos:** o [17 USC 106](https://www.law.cornell.edu/uscode/text/17/106) reserva obras derivadas ao titular, e o [17 USC 1201](https://www.law.cornell.edu/uscode/text/17/1201) restringe a quebra de proteções técnicas.
- **Permissões:** a autorização do tradutor não substitui a do titular do jogo. Por isso o catálogo depende de consulta a um advogado.

## 7. Plano

| Fase | Entrega | Critério de conclusão |
|---|---|---|
| 0 | Cancelamento nas cópias e ocultação dos dados do NAS | Cancelar no meio não deixa `.partial`; nenhum log mostra servidor ou compartilhamento |
| 1 | Biblioteca em pasta local ou NAS montado | Queda da rede não prende o `OP_LOCK` nem impede fechar a janela |
| 2 | Aplicação de patch local em xdelta3 e BPS | Base errada é recusada e o arquivo original continua intacto |
| 3 | Retomada, cache com limite e WebDAV | Arquivo alterado durante a cópia reinicia do zero |
| 4 | Catálogo de patches autorizados | Permissões registradas e consulta jurídica concluída |

Antes da fase 1, o `AGENTS.md` deve registrar que a biblioteca aceita só armazenamento do próprio usuário. Antes da fase 4, deve definir a regra para catálogos de patches.
