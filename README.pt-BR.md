# Satoshi Mirror Exchange

**Todo ativo público, lastreado em bitcoin. Todo mercado, negociável às 3h da manhã de um domingo. Todo detentor, seu próprio banco.**

Um sintético que espelha qualquer ativo de preço público — ações, ETFs, FIIs, CRI/CRA, títulos, commodities, índices — emitido contra bitcoin travado na camada 1 do Bitcoin. Nenhum ativo subjacente é comprado ou custodiado. O sintético acompanha o preço público, liquida em bitcoin e vive na sua carteira.

> **Status: v1.0 fechada na sua régua de 20 fatias (2026-12-17, [relatório](CONSOLIDATED_REPORT.md)) — 100% de desenho/motor/simulações, NÃO um produto: não implantado, não auditado, nenhum token existe, sem fundos reais, adoção zero.**
> O que existe hoje: o desenho (manifesto e whitepaper), uma simulação verificada (`simulate.py`), um protótipo de Fase 1 cujas idas e voltas completas de emissão/queima rodaram na **Signet** do Bitcoin (moedas de teste apenas, 2026-12-15 — `prototype/`, sequência do operador em `prototype/RUNBOOK.md`) e emulações rotuladas das fases seguintes (oráculo de limiar, AMM, emissão/resgate na Mirror Chain, perpétuos, derivativos). O que não existe: qualquer implantação, auditoria, rede viva ou token real. Tudo abaixo no presente descreve o **desenho**, salvo quando nomeia o protótipo/emulação. Não envie fundos a nenhum endereço que se diga mASSET ou qBTC.

Versão em inglês (completa e canônica): [README.md](README.md) · Manifesto: [MANIFESTO.md](MANIFESTO.md) · Desenho completo: [WHITEPAPER.md](WHITEPAPER.md)

Esta página é um resumo fiel em português; em caso de divergência, vale o README em inglês e os documentos canônicos.

## Como funciona (o desenho)

1. **Emitir contra bitcoin.** Trave qBTC valendo `CR × V` (razão de colateral alvo / linha de liquidação por classe: A 180% / 150%, B 210% / 170%, C 250% / 200%; o exemplo genérico usa 200% / 150%) e receba `V` de mASSET. O bitcoin nunca sai da lógica de custódia da camada 1 — fica num cofre Taproot MuSig2, e o qBTC é sua forma embrulhada resistente a quântica na Mirror Chain.
2. **Negociar no AMM.** Pools mASSET/qBTC centrados no preço do oráculo, 0,05% por troca, liquidação em cerca de 2 segundos. Emitir/resgatar (0,10% cada) é o respaldo que mantém cada pool honesto.
3. **Vender a descoberto do mesmo jeito, ao contrário.** Emissão inversa: mesmo colateral, ganho quando o ativo cai. Sem empréstimo, sem taxa de aluguel, sem recall. 1x no lançamento.
4. **Oráculo minimizado, mas declarado.** Conjunto de limiar 7 de 11, TWAP de 1 minuto para ativos líquidos e 5 minutos para ilíquidos e pós-mercado, ao menos 2 fontes independentes por ativo, e um preço de fechamento por classe. Movimento maior que 10% em 5 minutos sem segunda fonte, ou discordância do oráculo maior que 1%, pausa emissão e negociação daquele ativo. O resgate nunca pausa só por circuit breaker.
5. **Só preço — sem renda.** Desdobramentos ajustam a quantidade, mas dividendos, distribuições de FII e cupons de CRI NÃO são pagos: ninguém no sistema detém o subjacente. A renda de que você abre mão está declarada no paper (§5.4), não escondida.

## Exemplo verificado por simulação

Emitir **US$ 10.000 de mAAPL a 200% de colateral**: travar **0,421053 BTC** (20.000 / 47.500). Emitir **R$ 10.000 de mPETR4 a 200%**: R$ 10.000 = US$ 1.760,56 a USD/BRL 5,68, travar **0,074129 BTC** — ou 0,066716 BTC no alvo de 180% da Classe A.

| Cenário | Posição a 200% |
|---|---|
| BTC −25%, ativo parado | 150,00% — exatamente a linha de liquidação |
| BTC −33%, ativo parado | 134,00% — reforce ou seja liquidado |
| BTC −50%, ativo +10% | 90,91% — subcolateralizado; o fundo de seguro paga a diferença |

Preços ilustrativos datados de 8 de dezembro de 2026. Custo, na mesma régua (corrigido em 2026-12-18): as taxas de bolsa da rota tradicional (R$ 6,50 ida e volta em R$ 10.000) são *menores* que as do Mirror (R$ 10–20, AMM sem slippage); com o mesmo imposto de R$ 150 sobre um ganho de R$ 1.000 dos dois lados, R$ 156,50 contra R$ 160–170 — nenhuma economia de imposto é prometida ou medida, e o próprio imposto é condicional (dependendo do total de vendas de ações no mês e das regras vigentes, uma venda desse tamanho pode até cair na isenção mensal de vendas pequenas de ações). O caso do Mirror é acesso 24/7, autocustódia e liquidação em segundos, não a linha de taxa ou imposto. Negociar tokens on-chain não remove obrigações fiscais ou de declaração onde você vive; isto não é consultoria tributária.

## qBTC — o embrulho resistente a quântica

No desenho, o bitcoin é travado na camada 1 num cofre Taproot MuSig2 e emitido 1:1 como **qBTC** na Mirror Chain. A resistência quântica é híbrida e honestamente delimitada: ML-DSA-65 (NIST FIPS 204) nas autorizações de emissão/queima do embrulho, ML-KEM-1024 (FIPS 203) na troca de chaves, SPHINCS+ para chaves de cofre de longo prazo, endereço novo por trava (o que limita uma quebra a um cofre — a chave agregada de um cofre Taproot é pública desde a trava, então isso não esconde nada; ver QUANTUM_WRAP_SPEC.md §5.1), rotação de chaves publicada e pausa de emergência se um computador quântico criptograficamente relevante for demonstrado de forma crível. **O embrulho é resistente a quântica; o lastro na camada 1 não é**, até o próprio Bitcoin adotar endereços pós-quânticos. Ver [QUANTUM_WRAP_SPEC.md](QUANTUM_WRAP_SPEC.md).

## Limites honestos

Confiança minimizada, não 100% sem confiança: restam o conjunto de oráculos 7 de 11, a correção do código de cofre/rollup/qBTC e a honestidade dos preços públicos. Colateral de 200% sobrevive a uma queda de 25% do bitcoin, não de 50%. Não há implantação viva, não há auditoria e não há garantia de que os números se sustentem em produção. A oferta é faseada em tetos por ativo — US$ 100 mil, depois US$ 1M, depois US$ 10M — só após auditorias e histórico limpo, e só com o subfundo de seguro de 5% daquela classe semeado (por classe de ativo, DECISIONS.md §5). Ver [WHITEPAPER.md](WHITEPAPER.md) §12 e [RISKS.md](RISKS.md).

## Rodar (quickstart)

Pré-requisitos: Linux ou macOS (a CLI do ledger usa trava de arquivo e aberturas não bloqueantes do Unix; no Windows use WSL — Windows nativo não é suportado nem testado), Python 3.12+ (só biblioteca padrão; nada para instalar com pip). A primeira compilação do cargo leva minutos e centenas de megabytes de crates e saída de compilação, uma vez; as seguintes são rápidas. A demo de choque e o protótipo também precisam de Rust/cargo (verificado com Rust 1.100.1; instale via <https://rustup.rs> — o rustup põe o cargo em `~/.cargo/bin`, que um shell novo pode não ter no `PATH`). Na primeira compilação o cargo baixa as crates fixadas em `prototype/Cargo.lock` (rede necessária uma vez; testado de um cache vazio em 2026-12-17).

```bash
python3 simulate.py                  # referência matemática, segundos, só stdlib
(cd prototype && cargo build --bin mirror-mldsa)
python3 prototype/wp6_shock_demo.py
python3 -m unittest tests.test_runbook tests.test_simulate
# Suíte completa: mais de mil testes e LENTA (dezenas de minutos
# numa máquina carregada — pontos sem falha significam "rodando"):
python3 -m unittest discover -s tests -v
```

1.350 testes Python em 36 módulos e 72 testes Rust do cofre. Sem fundos reais; o protótipo usa só moedas de teste da Signet.

## Documentos

[MANIFESTO.md](MANIFESTO.md) · [WHITEPAPER.md](WHITEPAPER.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [ASSET_REGISTRY.md](ASSET_REGISTRY.md) · [ORACLE_SPEC.md](ORACLE_SPEC.md) · [QUANTUM_WRAP_SPEC.md](QUANTUM_WRAP_SPEC.md) · [RISKS.md](RISKS.md) · [ROADMAP.md](ROADMAP.md) · [V1_RULER.md](V1_RULER.md) · [CONSOLIDATED_REPORT.md](CONSOLIDATED_REPORT.md) · [DECISIONS.md](DECISIONS.md) · [GOOD_FIRST_ISSUES.md](GOOD_FIRST_ISSUES.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) · Licença MIT: [LICENSE](LICENSE)
