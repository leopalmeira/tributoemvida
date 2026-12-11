# Tributo em Vida — tributoemvida.org

> **"Quem dedica uma vida a servir merece ser homenageado em vida."**

Plataforma nacional independente de reconhecimento, indicação popular e contribuição via Pix para profissionais que dedicaram suas vidas ao serviço da sociedade brasileira.

---

## 1. Arquitetura e Organização

O projeto está isolado em `tributoemvida/` (preservando integralmente o projeto `NxBr` na raiz do repositório):

- `app/config.py`: Carregamento de variáveis de ambiente (`TRIBUTO_ENV`, PSP Pix, LGPD, limites de taxa, mídia).
- `app/database.py`: Banco SQLite em modo WAL com chaves estrangeiras, tabelas de indicações, homenageados, campanhas, contribuições Pix, webhooks idempotentes, repasses, vídeos, usuários/sessões e auditoria.
- `app/models.py`: Validação estrita Pydantic v2 (UFs brasileiras, 4 valores fixos Pix `R$ 1,00 / R$ 2,00 / R$ 5,00 / R$ 10,00`, consentimento LGPD obrigatório).
- `app/finance.py`: Motor contábil por campanha em centavos inteiros (`95%` protegidos para o homenageado / `5%` manutenção da plataforma).
- `app/pix_providers.py`: Arquitetura multi-PSP real (`MercadoPagoPixProvider`, `EfiBankPixProvider`, `AsaasPixProvider`) + geração local de QR Code SVG (`segno`) + validação de assinatura de webhook + `UnconfiguredPixProvider` (falha explícita HTTP 503 quando sem credenciais reais).
- `app/security.py`: Argon2id para senhas administrativas, sessões por cookie `HttpOnly` + Bearer, RBAC (`super_admin`, `editor`, `finance`, `reviewer`), rate limiting, validação de magic-bytes de imagens e mascaramento de chaves Pix/CPF/e-mail na transparência.
- `app/storage.py`: Armazenamento validado de fotos e recibos (suporte a diretório persistente local ou base URL de bucket S3/R2).
- `app/service.py` e `app/main.py`: Regras de negócio, API REST `/api/v1/*`, headers de segurança (`CSP`, `X-Frame-Options`, `nosniff`, `HSTS` em produção), `robots.txt`, `sitemap.xml` e todas as 13 rotas web.
- `static/`: Frontend responsivo mobile-first (`index.html`, `styles.css`, `js/app.js`, `js/floating.js`, `js/pix-widget.js`, `js/admin.js`, logotipos SVG e imagens ilustrativas das profissões).

---

## 2. Rotas Disponíveis

| Rota | Descrição |
|---|---|
| `/` | Página inicial (Hero, Fotografias Flutuantes, Servidores do Mês, Homenageado da Semana, 95%/5%, Como Funciona) |
| `/homenageados` | Galeria permanente com filtros por profissão, estado e cidade |
| `/homenageado/:slug` | Página individual do homenageado, história, campanha, contribuições e vídeos |
| `/homenageado-da-semana` | Destaque semanal com painel financeiro real e contribuição Pix |
| `/homenageados-do-mes` | Seleção mensal de homenageados |
| `/indicar` | Formulário público de indicação (fica pendente de análise e autorização LGPD) |
| `/homenagem-de-despedida` | Página institucional para organizar homenagens coletivas a servidores no último dia de serviço ou aposentadoria |
| `/como-funciona` | Etapas 01 a 04 e regra 95% / 5% |
| `/transparencia` | Prestação de contas em tempo real vinda do banco de dados (com chaves mascaradas) |
| `/videos` | Vídeos autorizados das entregas via Pix |
| `/sobre` | História e independência institucional do movimento |
| `/privacidade` | Política de Privacidade e LGPD |
| `/termos` | Termos de Uso |
| `/admin` | Painel administrativo protegido com auditoria e backup |

---

## 2.1 Programa de Homenagem de Despedida

A rota `/homenagem-de-despedida` apresenta uma modalidade própria de reconhecimento social: organizar uma homenagem para presentear o servidor público em seu último dia de trabalho, na aposentadoria ou no encerramento de sua trajetória profissional.

A iniciativa é voltada a colegas de equipe, familiares, amigos, associações e grupos da sociedade civil. A homenagem pode reunir:
- Mensagens de agradecimento de colegas e familiares.
- Fotografias e vídeos autorizados que contem a trajetória profissional.
- Certificado, placa, quadro comemorativo ou álbum de memórias.
- Organização de uma entrega presencial no último dia de serviço ou em cerimônia de aposentadoria.
- Registro em vídeo da entrega, somente com consentimento dos envolvidos.

A página explica as etapas de organização e direciona o interessado ao formulário de indicação para apresentar a história do profissional. A indicação não representa aprovação automática, agendamento de cerimônia ou autorização para entrar em repartições. A equipe deverá analisar as informações, confirmar a vontade do homenageado e solicitar as autorizações necessárias antes de publicar materiais ou realizar atividades em instalações de terceiros.

**Independência institucional:** o Tributo em Vida é uma iniciativa independente da sociedade civil. Não é órgão público, não representa governos e não fala em nome de repartições ou instituições. A identidade visual institucional serve para transmitir seriedade e compromisso social, sem afirmar que o projeto possui registro ou natureza jurídica de ONG caso isso não esteja formalmente constituído.

---

## 3. Execução Local

A partir da raiz `c:\Users\Guilherme\Desktop\nxbr`:

```powershell
cd tributoemvida
..\.venv\Scripts\python.exe -m uvicorn run:app --host 127.0.0.1 --port 8000 --reload
```

Acesse: `http://127.0.0.1:8000` (Documentação OpenAPI em desenvolvimento: `http://127.0.0.1:8000/api/docs`).

Para criar o primeiro administrador ao iniciar:

```powershell
$env:TRIBUTO_ADMIN_EMAIL="admin@tributoemvida.org"
$env:TRIBUTO_ADMIN_PASSWORD="SuaSenhaForteAqui!2026"
..\.venv\Scripts\python.exe -m uvicorn run:app --host 127.0.0.1 --port 8000
```

---

## 4. Configuração de Pagamentos Pix Reais

Defina `TRIBUTO_PIX_PROVIDER` e as credenciais correspondentes no `.env` ou nas variáveis do servidor. **Sem essas variáveis, a criação de cobranças Pix retorna HTTP 503 informando exatamente o que falta configurar (nenhum pagamento é simulado).**

### Opção A — Mercado Pago (`TRIBUTO_PIX_PROVIDER=mercadopago`)
- `MERCADOPAGO_ACCESS_TOKEN`: Token de produção do Mercado Pago.
- `MERCADOPAGO_WEBHOOK_SECRET`: Segredo de assinatura configurado no painel de Webhooks.
- URL de Webhook para cadastrar no Mercado Pago: `https://tributoemvida.org/api/v1/webhooks/pix/mercadopago`

### Opção B — Efí Bank / Gerencianet (`TRIBUTO_PIX_PROVIDER=efi`)
- `EFI_CLIENT_ID` e `EFI_CLIENT_SECRET`
- `EFI_PIX_KEY`: Chave Pix da conta recebedora
- `EFI_CERT_PATH`: Caminho do certificado `.pem` mTLS no servidor
- `EFI_SANDBOX`: `false` em produção (`true` em homologação Efí)
- `EFI_WEBHOOK_HMAC_SECRET`: Segredo HMAC validado no header `x-efi-signature` ou query `hmac`
- URL de Webhook: `https://tributoemvida.org/api/v1/webhooks/pix/efi`

### Opção C — Asaas (`TRIBUTO_PIX_PROVIDER=asaas`)
- `ASAAS_API_KEY`: Chave de API Asaas
- `ASAAS_WEBHOOK_TOKEN`: Token enviado no header `asaas-access-token`
- `ASAAS_SANDBOX`: `false` em produção
- URL de Webhook: `https://tributoemvida.org/api/v1/webhooks/pix/asaas`

---

## 5. Testes Automatizados

Execute a partir de `c:\Users\Guilherme\Desktop\nxbr`:

```powershell
.\.venv\Scripts\python.exe -m pytest tributoemvida\tests\test_tributo_em_vida.py -v
```

A suíte valida:
- Todas as 13 rotas HTML + `robots.txt` + `sitemap.xml` + cabeçalhos de segurança.
- Ausência de valores ou arrecadações fictícias quando o banco está vazio.
- Formulário de indicação, proteção anti-spam (honeypot), consentimento LGPD e upload seguro por magic-bytes.
- Login administrativo Argon2id, RBAC por perfil, bloqueio LGPD de foto/vídeo sem consentimento, auditoria e mascaramento de chaves Pix.
- Cálculo exato 95% / 5%, 4 valores fixos (`R$ 1,00`, `R$ 2,00`, `R$ 5,00`, `R$ 10,00`), cobranças individuais com QR Code, rejeição de webhook forjado, confirmação idempotente e dedução por estorno.

---

## 6. Publicação no Render (`https://tributoemvida.org`)

1. Utilize o arquivo [`render.yaml`](render.yaml) (já configurado com disco persistente `/var/data` para SQLite WAL, uploads e backups, `TRIBUTO_ENV=production` e `TRIBUTO_SECRET_KEY` gerada automaticamente).
2. Configure no painel do Render as variáveis secretas:
   - `TRIBUTO_ADMIN_EMAIL` e `TRIBUTO_ADMIN_PASSWORD`
   - `TRIBUTO_PIX_PROVIDER` e as credenciais do provedor Pix escolhido
   - (Recomendado para vídeos pesados) URLs de vídeos hospedados em Cloudflare R2, AWS S3, Bunny Stream, Vimeo ou YouTube Embed.
3. No painel do Render (`Settings -> Custom Domains`), adicione `tributoemvida.org` e `www.tributoemvida.org` e aponte os registros DNS (CNAME/ALIAS) no registrador do domínio para habilitar HTTPS automático.
4. Após o deploy, teste `/api/v1/health` (deve retornar `"pix_configured": true`) e execute uma contribuição real de **R$ 1,00** para validar a confirmação automática via webhook antes da divulgação pública.
