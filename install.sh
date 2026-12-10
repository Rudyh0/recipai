#!/usr/bin/env bash
# =============================================================================
#  Installer voor RecipAI op een Ubuntu-server
# =============================================================================
#
#  Eén commando (als root of met sudo):
#
#    curl -fsSL https://raw.githubusercontent.com/Rudyh0/recipai/main/install.sh | sudo bash
#
#  Wat hij doet:
#    - installeert nginx, git, UFW, Python 3 en (zonder Cloudflare) certbot, allemaal uit Ubuntu zelf
#    - haalt RecipAI op van GitHub: de website in /var/www/recipai, de server in /opt/recipai
#    - start de RecipAI-server (alleen op 127.0.0.1) met een eigen systeemgebruiker
#    - laat RecipAI alleen draaien op het domein dat je opgeeft
#    - HTTPS: via Let's Encrypt, of met een eigen certificaat achter Cloudflare
#    - maakt elke nacht een back-up van de database (14 dagen bewaard)
#    - haalt (als je wilt) elke 10 minuten zelf nieuwe versies op van GitHub
#    - vertaalt recepten met een eigen vertaler op deze server (geen DeepL, Google of AI van anderen);
#      met genoeg geheugen ook met een eigen taalmodel (llama.cpp) dat de context van het hele recept snapt
#
#  Samen met "... en de Duitse streken" en Marble Tycoon op één server:
#    - alle namen beginnen met recipai (mappen, diensten, nginx-bestanden, gebruiker)
#    - een eigen poort voor de server (nooit die van de andere apps)
#    - geen "standaardsite" in nginx: het vangnet van de Duitse streken blijft de baas
#    - de bestanden van de andere apps worden niet aangeraakt
#    - een eigen domein is verplicht; de installer controleert dat
#
#  Nog een keer draaien = bijwerken. Je instellingen blijven bewaard.
#
#  Opties (allemaal optioneel; zonder opties stelt de installer vragen):
#    --domein NAAM          domeinnaam, bijv. recipai.rudymedia.nl
#    --cloudflare ja|nee    loopt het domein via Cloudflare met de proxy aan?
#    --email ADRES          e-mailadres voor Let's Encrypt (mag leeg)
#    --autoupdate ja|nee    automatisch nieuwe versies van GitHub ophalen
#    --registratie ja|nee   mogen bezoekers zelf een account maken?
#    --ai anthropic|openai|uit
#                           AI-hulp voor pagina's zonder receptgegevens (optioneel)
#    --ai-sleutel SLEUTEL   API-sleutel voor de AI
#    --ai-url URL           alleen bij openai: adres van een OpenAI-compatibele API
#                           (bijv. http://127.0.0.1:11434/v1 voor Ollama)
#    --ai-model NAAM        model (standaard: claude-haiku-5-5 of gpt-4o-mini)
#    --vertalen ja|nee      recepten in een andere taal vertalen met de eigen vertaler
#                           (draait op deze server zelf; haalt eenmalig ±0,6 GB taalmodellen op)
#    --vertaler-kwaliteit beste|hoog|snel
#                           beste: eerst de snelle vertaling, daarna verfijnd door een eigen taalmodel dat het hele
#                                  recept met context vertaalt (±5 of ±7 GB download; vanaf 8 GB geheugen)
#                           hoog: vloeiender Nederlands, ±0,8 GB geheugen; snel: ±0,4 GB
#                           (standaard kiest de installer op basis van het geheugen)
#    --taalmodel auto|NAAM|uit
#                           welk taalmodel voor "beste" (standaard auto: Gemma 4 12B vanaf 16 GB geheugen en 4 kernen,
#                           anders Gemma 4 E4B vanaf 8 GB en 2 kernen; of kies zelf: gemma-4-12b, gemma-4-e4b;
#                           gemma-3-4b is alleen bedoeld om te testen)
#    --browserhulp ja|nee   sites die een gewone aanvraag weigeren of het recept pas met JavaScript tonen,
#                           openen met een eigen headless Chromium op deze server (standaard: ja)
#    --branch NAAM          GitHub-branch (standaard: main)
#    --ja                   geen vragen stellen, standaardwaarden gebruiken
#    --verwijder            RecipAI weer verwijderen
#                           (met --ja zonder vragen; de database blijft dan staan)
# =============================================================================

set -euo pipefail

REPO_URL="https://github.com/Rudyh0/recipai.git"
STANDAARD_DOMEIN="recipai.rudymedia.nl"
NAAM="recipai"
CONFIG_DIR="/etc/$NAAM"
CONFIG="$CONFIG_DIR/config"
ENV_FILE="$CONFIG_DIR/env"
BRON_DIR="/opt/$NAAM/bron"
DIENST_DIR="/opt/$NAAM/dienst"
WEB_DIR="/var/www/$NAAM"
ACME_DIR="/var/www/$NAAM-acme"
SSL_DIR="/etc/nginx/$NAAM-ssl"
NGINX_SITE="/etc/nginx/sites-available/$NAAM"
UPDATE_BIN="/usr/local/bin/$NAAM-update"
BEHEER_BIN="/usr/local/bin/$NAAM"
DATA_DIR="/var/lib/$NAAM"
BACKUP_DIR="/var/backups/$NAAM"
VENV_DIR="/opt/$NAAM/venv"
BROWSERS_DIR="/opt/$NAAM/browsers"
BROWSER_GEBRUIKER="$NAAM-browser"
BROWSER_ENV="/etc/$NAAM/browser.env"
TAALMODEL_DIR="/opt/$NAAM/taalmodel"
TAALMODEL_GEBRUIKER="$NAAM-taalmodel"
TAALMODEL_ENV="/etc/$NAAM/taalmodel.env"
DIENST_GEBRUIKER="$NAAM"
EERSTE_POORT=8820
# Andere apps op deze server (alleen lezen, nooit wijzigen)
ANDERE_CONFIGS="/etc/duitse-streken/config /etc/marble-tycoon/config"

# ------------------------------------------------------------------ uiterlijk

if [ -t 1 ]; then
  BOLD=$'\e[1m'; DIM=$'\e[2m'; GROEN=$'\e[32m'; GEEL=$'\e[33m'; ROOD=$'\e[31m'; BLAUW=$'\e[34m'; RESET=$'\e[0m'
else
  BOLD=""; DIM=""; GROEN=""; GEEL=""; ROOD=""; BLAUW=""; RESET=""
fi

stap() { echo; echo "${BOLD}${BLAUW}==>${RESET} ${BOLD}$*${RESET}"; }
ok()   { echo "  ${GROEN}✓${RESET} $*"; }
info() { echo "  ${DIM}•${RESET} $*"; }
let_op() { echo "  ${GEEL}!${RESET} $*"; }
fout() { echo; echo "${ROOD}${BOLD}Fout:${RESET} $*" >&2; exit 1; }

HEEFT_TTY=0
if [ -r /dev/tty ] && { : < /dev/tty; } 2>/dev/null; then HEEFT_TTY=1; fi

vraag() {
  local tekst="$1" standaard="${2:-}" antwoord=""
  if [ "$ALLES_JA" = 1 ] || [ "$HEEFT_TTY" = 0 ]; then
    printf '%s' "$standaard"
    return
  fi
  if [ -n "$standaard" ]; then
    printf '  %s %s[%s]%s: ' "$tekst" "$DIM" "$standaard" "$RESET" > /dev/tty
  else
    printf '  %s: ' "$tekst" > /dev/tty
  fi
  IFS= read -r antwoord < /dev/tty || true
  printf '%s' "${antwoord:-$standaard}"
}

vraag_geheim() {
  local tekst="$1" antwoord=""
  if [ "$ALLES_JA" = 1 ] || [ "$HEEFT_TTY" = 0 ]; then
    return
  fi
  printf '  %s: ' "$tekst" > /dev/tty
  IFS= read -rs antwoord < /dev/tty || true
  printf '\n' > /dev/tty
  printf '%s' "$antwoord"
}

ja_nee() {
  local a
  a="$(vraag "$1 (j/n)" "$2")"
  case "$a" in j|J|ja|Ja|JA|y|Y|yes) return 0 ;; *) return 1 ;; esac
}

normaliseer_jn() {
  case "${1:-}" in j|J|ja|Ja|JA|y|Y|yes|true|1|open) echo "ja" ;; n|N|nee|Nee|NEE|no|false|0|dicht) echo "nee" ;; *) echo "" ;; esac
}

# ------------------------------------------------------------------ opties

DOMEIN=""; CLOUDFLARE=""; EMAIL=""; EMAIL_GEZET=0; AUTOUPDATE=""; BRANCH=""; ALLES_JA=0; VERWIJDER=0
REGISTRATIE=""; AI=""; AI_SLEUTEL=""; AI_SLEUTEL_GEZET=0; AI_URL=""; AI_MODEL=""
VERTALEN=""; KWALITEIT=""; BROWSERHULP=""; TAALMODEL=""; LEZEN=""

while [ $# -gt 0 ]; do
  case "$1" in
    --domein|--domain) DOMEIN="${2:-}"; shift ;;
    --cloudflare) CLOUDFLARE="$(normaliseer_jn "${2:-}")"; shift ;;
    --email) EMAIL="${2:-}"; EMAIL_GEZET=1; shift ;;
    --autoupdate) AUTOUPDATE="$(normaliseer_jn "${2:-}")"; shift ;;
    --registratie) REGISTRATIE="$(normaliseer_jn "${2:-}")"; shift ;;
    --ai) AI="${2:-}"; shift ;;
    --ai-sleutel|--ai-key) AI_SLEUTEL="${2:-}"; AI_SLEUTEL_GEZET=1; shift ;;
    --ai-url) AI_URL="${2:-}"; shift ;;
    --ai-model) AI_MODEL="${2:-}"; shift ;;
    --vertalen) VERTALEN="${2:-}"; shift ;;
    --vertaler-kwaliteit) KWALITEIT="${2:-}"; shift ;;
    --browserhulp) BROWSERHULP="${2:-}"; shift ;;
    --taalmodel) TAALMODEL="${2:-}"; shift ;;
    --lezen) LEZEN="${2:-}"; shift ;;
    --deepl-sleutel|--deepl-key|--libretranslate-url|--libretranslate-sleutel)
      let_op "$1 wordt niet meer gebruikt: RecipAI vertaalt zelf, zonder diensten van anderen."; shift ;;
    --branch) BRANCH="${2:-}"; shift ;;
    --ja|--yes|-y) ALLES_JA=1 ;;
    --verwijder|--uninstall) VERWIJDER=1 ;;
    -h|--help) awk 'NR == 1 { next } /^set -euo pipefail/ { exit } { print }' "$0" 2>/dev/null || true; exit 0 ;;
    *) fout "Onbekende optie: $1 (zie --help)" ;;
  esac
  shift
done

case "$AI" in
  ""|anthropic|openai) ;;
  claude) AI="anthropic" ;;
  ollama) AI="openai" ;;
  uit|nee|off|none|geen) AI="uit" ;;
  *) fout "--ai moet anthropic, openai of uit zijn" ;;
esac

case "$VERTALEN" in
  "") ;;
  j|J|ja|Ja|y|yes|aan|lokaal|eigen) VERTALEN="ja" ;;
  deepl|libretranslate|libre|ai) info "--vertalen $VERTALEN: RecipAI vertaalt nu zelf, met de eigen vertaler op deze server."; VERTALEN="ja" ;;
  n|N|nee|Nee|no|uit|off|geen) VERTALEN="nee" ;;
  *) fout "--vertalen moet ja of nee zijn" ;;
esac
case "$BROWSERHULP" in
  "") ;;
  j|J|ja|Ja|y|yes|aan) BROWSERHULP="ja" ;;
  n|N|nee|Nee|no|uit|off) BROWSERHULP="nee" ;;
  *) fout "--browserhulp moet ja of nee zijn" ;;
esac
case "$LEZEN" in
  "") ;;
  j|J|ja|Ja|y|yes|aan) LEZEN="ja" ;;
  n|N|nee|Nee|no|uit|off) LEZEN="nee" ;;
  *) fout "--lezen moet ja of nee zijn" ;;
esac
case "$KWALITEIT" in
  ""|hoog|snel) ;;
  beste) KWALITEIT=""; [ -n "$TAALMODEL" ] || TAALMODEL="auto" ;;
  *) fout "--vertaler-kwaliteit moet beste, hoog of snel zijn" ;;
esac
case "$TAALMODEL" in
  ""|auto) ;;
  n|N|nee|Nee|no|uit|off|geen) TAALMODEL="uit" ;;
  *[!a-z0-9.-]*) fout "--taalmodel moet auto, uit of de naam van een model zijn (bijv. gemma-3-4b)" ;;
esac
if [ -n "$KWALITEIT" ] && [ -z "$TAALMODEL" ]; then TAALMODEL="uit"; fi  # hoog of snel gekozen: zonder taalmodel
TAALMODEL_ARG="$TAALMODEL"   # wat je zelf (met een optie) koos; leeg = de installer kiest of vraagt
TAALMODEL_GEVRAAGD=""

# ------------------------------------------------------------------ controles

[ "$(id -u)" = 0 ] || fout "Draai de installer als root, bijvoorbeeld met: curl -fsSL ... | sudo bash"

if [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  . /etc/os-release
fi
if [ "${ID:-}" != "ubuntu" ] && [ "${ID_LIKE:-}" != "debian" ] && [ "${ID:-}" != "debian" ]; then
  fout "Deze installer is gemaakt voor Ubuntu (gevonden: ${PRETTY_NAME:-onbekend})."
fi
if [ "${ID:-}" = "ubuntu" ]; then
  case "${VERSION_ID:-}" in
    22.04|24.04|24.10|25.04|25.10|26.04) ;;
    *) let_op "Getest voor Ubuntu 22.04 en 24.04; jij hebt ${PRETTY_NAME:-onbekend}. Het kan werken, maar zonder garantie." ;;
  esac
fi
command -v apt-get >/dev/null 2>&1 || fout "apt-get niet gevonden."

echo "${BOLD}Installer: RecipAI${RESET} ${DIM}(${PRETTY_NAME:-Linux})${RESET}"

# Wat weten we van de andere apps op deze server? (alleen lezen)
ANDERE_DOMEINEN=""; ANDERE_POORTEN=""
for f in $ANDERE_CONFIGS; do
  [ -r "$f" ] || continue
  d="$(sed -n "s/^CFG_DOMEIN=//p" "$f" | head -n 1 | tr -d "'\"")"
  p="$(sed -n "s/^CFG_API_POORT=//p" "$f" | head -n 1 | tr -d "'\"")"
  [ -n "$d" ] && ANDERE_DOMEINEN="$ANDERE_DOMEINEN $d"
  [ -n "$p" ] && ANDERE_POORTEN="$ANDERE_POORTEN $p"
  info "$(basename "$(dirname "$f")") gevonden${d:+ op $d}; die laat ik met rust."
done

# ------------------------------------------------------------------ verwijderen

if [ "$VERWIJDER" = 1 ]; then
  stap "RecipAI verwijderen"
  if [ "$ALLES_JA" = 0 ]; then
    ja_nee "Weet je het zeker? De website, de server en de instellingen worden verwijderd" "n" || { info "Niets gedaan."; exit 0; }
  fi
  for unit in "$NAAM-update.timer" "$NAAM-backup.timer" "$NAAM-server.service" "$NAAM-browser.service" "$NAAM-taalmodel.service"; do
    systemctl disable --now "$unit" >/dev/null 2>&1 || true
  done
  rm -f "/etc/systemd/system/$NAAM-update.timer" "/etc/systemd/system/$NAAM-update.service" "$UPDATE_BIN" "$BEHEER_BIN" \
        "/etc/systemd/system/$NAAM-backup.timer" "/etc/systemd/system/$NAAM-backup.service" \
        "/etc/systemd/system/$NAAM-server.service" "/etc/systemd/system/$NAAM-browser.service" \
        "/etc/systemd/system/$NAAM-taalmodel.service" \
        "/etc/letsencrypt/renewal-hooks/deploy/$NAAM-nginx.sh"
  userdel "$BROWSER_GEBRUIKER" >/dev/null 2>&1 || true
  userdel "$TAALMODEL_GEBRUIKER" >/dev/null 2>&1 || true
  systemctl daemon-reload || true
  if ja_nee "Ook alle accounts en opgeslagen recepten verwijderen (inclusief back-ups)?" "n"; then
    rm -rf "$DATA_DIR" "$BACKUP_DIR"
    userdel "$DIENST_GEBRUIKER" >/dev/null 2>&1 || true
    ok "Accounts en recepten verwijderd."
  else
    rm -rf "$DATA_DIR/modellen"
    info "De database blijft staan in $DATA_DIR."
  fi
  rm -f "/etc/nginx/sites-enabled/$NAAM" "$NGINX_SITE"
  if command -v nginx >/dev/null 2>&1 && nginx -t >/dev/null 2>&1; then systemctl reload nginx || true; fi
  rm -rf "$WEB_DIR" "$ACME_DIR" "/opt/$NAAM" "$SSL_DIR" "$CONFIG_DIR"
  ok "Verwijderd. nginx, UFW, de andere apps en eventuele Let's Encrypt-certificaten zijn blijven staan."
  exit 0
fi

# ------------------------------------------------------------------ bestaande instellingen

BESTAAND=0
if [ -f "$CONFIG" ]; then
  BESTAAND=1
  info "Er staat al een installatie. Die wordt bijgewerkt; je instellingen blijven staan."
  # shellcheck disable=SC1090
  . "$CONFIG"
  DOMEIN="${DOMEIN:-${CFG_DOMEIN:-}}"
  CLOUDFLARE="${CLOUDFLARE:-${CFG_CLOUDFLARE:-}}"
  [ "$EMAIL_GEZET" = 1 ] || EMAIL="${CFG_EMAIL:-}"
  AUTOUPDATE="${AUTOUPDATE:-${CFG_AUTOUPDATE:-}}"
  REGISTRATIE="${REGISTRATIE:-${CFG_REGISTRATIE:-}}"
  BRANCH="${BRANCH:-${CFG_BRANCH:-}}"
  API_POORT="${CFG_API_POORT:-}"
  TAALMODEL="${TAALMODEL:-${CFG_TAALMODEL:-}}"
fi
BRANCH="${BRANCH:-main}"

# AI-instellingen staan apart (met de sleutel erin, alleen leesbaar voor root)
OUD_AI=""; OUD_AI_SLEUTEL=""; OUD_AI_URL=""; OUD_AI_MODEL=""
if [ -f "$ENV_FILE" ]; then
  OUD_AI="$(sed -n 's/^RECIPAI_AI_PROVIDER=//p' "$ENV_FILE" | head -n 1)"
  OUD_AI_SLEUTEL="$(sed -n 's/^RECIPAI_AI_KEY=//p' "$ENV_FILE" | head -n 1)"
  OUD_AI_URL="$(sed -n 's/^RECIPAI_AI_URL=//p' "$ENV_FILE" | head -n 1)"
  OUD_AI_MODEL="$(sed -n 's/^RECIPAI_AI_MODEL=//p' "$ENV_FILE" | head -n 1)"
  OUD_VERTALEN="$(sed -n 's/^RECIPAI_TRANSLATE=//p' "$ENV_FILE" | head -n 1)"
  OUD_KWALITEIT="$(sed -n 's/^RECIPAI_VERTALER_KWALITEIT=//p' "$ENV_FILE" | head -n 1)"
fi
OUD_VERTALEN="${OUD_VERTALEN:-}"; OUD_KWALITEIT="${OUD_KWALITEIT:-}"

# ------------------------------------------------------------------ vragen

stap "Instellingen"

domein_in_gebruik() {
  # Geeft het nginx-bestand terug dat dit domein al gebruikt (behalve ons eigen bestand).
  local d="$1" f
  for f in /etc/nginx/sites-enabled/* /etc/nginx/conf.d/*.conf; do
    [ -e "$f" ] || continue
    [ "$(readlink -f "$f")" = "$(readlink -f "$NGINX_SITE" 2>/dev/null || echo -)" ] && continue
    if grep -Eqs "^[[:space:]]*server_name[^;]*[[:space:]]${d//./\\.}([[:space:];]|$)" "$f"; then echo "$f"; return 0; fi
  done
  return 1
}

while :; do
  if [ -z "$DOMEIN" ]; then
    DOMEIN="$(vraag "Op welk domein moet RecipAI draaien?" "$STANDAARD_DOMEIN")"
  fi
  DOMEIN="$(printf '%s' "$DOMEIN" | tr '[:upper:]' '[:lower:]' | sed -e 's#^https\?://##' -e 's#/.*##' -e 's/^ *//; s/ *$//')"
  PROBLEEM=""
  if ! printf '%s' "$DOMEIN" | grep -Eq '^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$'; then
    PROBLEEM="\"$DOMEIN\" is geen geldige domeinnaam."
  elif [[ " $ANDERE_DOMEINEN " == *" $DOMEIN "* ]]; then
    PROBLEEM="$DOMEIN is al van een andere app op deze server. Kies een eigen (sub)domein, bijvoorbeeld recipai.${DOMEIN#*.}"
  elif BEZET_DOOR="$(domein_in_gebruik "$DOMEIN")"; then
    PROBLEEM="$DOMEIN wordt al gebruikt door een andere site in nginx ($BEZET_DOOR). Kies een ander (sub)domein."
  fi
  [ -z "$PROBLEEM" ] && break
  if [ "$ALLES_JA" = 1 ] || [ "$HEEFT_TTY" = 0 ]; then fout "$PROBLEEM"; fi
  let_op "$PROBLEEM"
  DOMEIN=""
done
ok "Domein: $DOMEIN"

if [ -z "$CLOUDFLARE" ]; then
  if ja_nee "Loopt $DOMEIN via Cloudflare met de proxy aan (oranje wolkje)?" "n"; then CLOUDFLARE="ja"; else CLOUDFLARE="nee"; fi
fi
ok "Cloudflare-proxy: $CLOUDFLARE"

if [ "$CLOUDFLARE" = "nee" ] && [ "$EMAIL_GEZET" = 0 ] && [ "$BESTAAND" = 0 ]; then
  EMAIL="$(vraag "E-mailadres voor Let's Encrypt (voor verloopmeldingen, mag leeg)" "")"
fi
if [ -n "$EMAIL" ] && ! printf '%s' "$EMAIL" | grep -Eq '^[^@ ]+@[^@ ]+\.[^@ ]+$'; then
  let_op "\"$EMAIL\" lijkt geen e-mailadres; ik ga verder zonder."
  EMAIL=""
fi

if [ -z "$REGISTRATIE" ]; then
  if ja_nee "Mogen bezoekers zelf een account maken?" "j"; then REGISTRATIE="ja"; else REGISTRATIE="nee"; fi
fi
ok "Zelf een account maken: $REGISTRATIE"

# AI is optioneel. Zonder AI leest RecipAI recepten via de gegevens die receptensites zelf meesturen.
if [ -z "$AI" ]; then
  if [ -n "$OUD_AI" ]; then
    AI="$OUD_AI"
  elif [ "$ALLES_JA" = 1 ] || [ "$HEEFT_TTY" = 0 ]; then
    AI="uit"
  else
    info "Optioneel: AI-hulp voor pagina's zonder receptgegevens (vertalen doet RecipAI zelf)."
    info "Zonder AI werkt RecipAI met vrijwel alle grote receptensites."
    if ja_nee "AI-hulp aanzetten?" "n"; then
      case "$(vraag "Welke AI? anthropic (Claude) of openai (ook voor Ollama, Mistral, Groq, OpenRouter)" "anthropic")" in
        openai|ollama|OpenAI) AI="openai" ;;
        *) AI="anthropic" ;;
      esac
    else
      AI="uit"
    fi
  fi
fi
if [ "$AI" != "uit" ]; then
  [ -n "$AI_URL" ] || AI_URL="$OUD_AI_URL"
  [ -n "$AI_MODEL" ] || AI_MODEL="$OUD_AI_MODEL"
  if [ "$AI_SLEUTEL_GEZET" = 0 ]; then AI_SLEUTEL="$OUD_AI_SLEUTEL"; fi
  if [ "$AI" = "openai" ] && [ -z "$AI_URL" ]; then
    AI_URL="$(vraag "Adres van de API (leeg = OpenAI zelf; Ollama: http://127.0.0.1:11434/v1)" "https://api.openai.com/v1")"
  fi
  if [ -z "$AI_SLEUTEL" ] && [ "$AI_SLEUTEL_GEZET" = 0 ]; then
    AI_SLEUTEL="$(vraag_geheim "API-sleutel (wordt niet getoond; leeg bij Ollama)")"
  fi
  if [ "$AI" = "anthropic" ] && [ -z "$AI_SLEUTEL" ]; then
    let_op "Geen API-sleutel opgegeven; AI-hulp blijft uit."
    AI="uit"
  fi
fi
ok "AI-hulp: $AI${AI_MODEL:+ ($AI_MODEL)}"

# Vertalen: met de eigen vertaler, helemaal op deze server (taalmodellen van OPUS-MT, CC-BY 4.0)
GEHEUGEN_MB="$(awk '/^MemTotal:/ { print int($2 / 1024) }' /proc/meminfo 2>/dev/null || true)"
GEHEUGEN_MB="${GEHEUGEN_MB:-0}"
if [ -z "$VERTALEN" ]; then
  if [ -n "$OUD_VERTALEN" ]; then
    if [ "$OUD_VERTALEN" = "uit" ]; then VERTALEN="nee"; else VERTALEN="ja"; fi
  elif [ "$ALLES_JA" = 1 ] || [ "$HEEFT_TTY" = 0 ]; then
    if [ "$GEHEUGEN_MB" -ge 1500 ]; then VERTALEN="ja"; else VERTALEN="nee"; fi
  else
    info "RecipAI kan recepten in een andere taal naar het Nederlands vertalen. Dat doet een eigen vertaler"
    info "op deze server: geen DeepL, Google of AI van anderen. Maten en hoeveelheden blijven gelijk."
    info "De installer haalt daarvoor eenmalig ±0,6 GB aan taalmodellen op; minder gangbare talen volgen vanzelf."
    STANDAARD_V="j"
    [ "$GEHEUGEN_MB" -lt 1500 ] && STANDAARD_V="n"
    if ja_nee "Eigen vertaler installeren?" "$STANDAARD_V"; then VERTALEN="ja"; else VERTALEN="nee"; fi
  fi
fi
VERTALER_MAX=3
if [ "$VERTALEN" = "ja" ]; then
  [ -n "$KWALITEIT" ] || KWALITEIT="$OUD_KWALITEIT"
  if [ -z "$KWALITEIT" ]; then
    if [ "$GEHEUGEN_MB" -ge 3500 ]; then KWALITEIT="hoog"; else KWALITEIT="snel"; fi
  fi
  if [ "$GEHEUGEN_MB" -ge 6000 ]; then VERTALER_MAX=4; elif [ "$GEHEUGEN_MB" -lt 1500 ]; then VERTALER_MAX=2; fi
  if [ "$GEHEUGEN_MB" -gt 0 ] && [ "$GEHEUGEN_MB" -lt 1500 ]; then
    let_op "Deze server heeft ${GEHEUGEN_MB} MB geheugen; de vertaler gebruikt daar ±400 MB van."
  fi
  ok "Eigen vertaler: ja (kwaliteit $KWALITEIT)"
else
  KWALITEIT="${KWALITEIT:-snel}"
  ok "Eigen vertaler: nee"
fi

# Beste vertaling: een eigen taalmodel (llama.cpp met een open model) dat het hele recept in één keer vertaalt, met de
# context erbij. Draait als eigen dienst op deze server (alleen intern) en verfijnt de snelle vertaling op de achtergrond.
KERNEN="$(nproc 2>/dev/null || echo 1)"
# Wat het kleinste taalmodel nodig heeft (Gemma 4 E4B; het grotere Gemma 4 12B vanaf 16 GB en 4 kernen). Gelijk aan
# server/recipai/taalmodel.json: dat controleert de test. De installer kiest straks het beste model dat past.
TM_MIN_GEHEUGEN=7000
TM_MIN_KERNEN=2
[ -n "$TAALMODEL_ARG" ] && TAALMODEL_GEVRAAGD=1
if [ "$VERTALEN" != "ja" ]; then
  TAALMODEL="uit"
else
  # Stond het taalmodel eerder vanzelf uit omdat er toen niets paste (vroeger was 16 GB nodig), dan nu opnieuw kijken.
  if [ "$TAALMODEL" = "uit" ] && [ -z "$TAALMODEL_ARG" ] && [ "${CFG_TAALMODEL:-}" = "uit" ] && [ "${CFG_TAALMODEL_GEVRAAGD:-}" != 1 ] \
     && { [ "$GEHEUGEN_MB" -lt 15000 ] || [ "$KERNEN" -lt 4 ]; } \
     && [ "$GEHEUGEN_MB" -ge "$TM_MIN_GEHEUGEN" ] && [ "$KERNEN" -ge "$TM_MIN_KERNEN" ]; then
    TAALMODEL=""
  fi
  if [ -z "$TAALMODEL" ]; then
    if [ "$GEHEUGEN_MB" -ge "$TM_MIN_GEHEUGEN" ] && [ "$KERNEN" -ge "$TM_MIN_KERNEN" ]; then
      TAALMODEL_GEVRAAGD=1
      if [ "$ALLES_JA" = 1 ] || [ "$HEEFT_TTY" = 0 ]; then
        TAALMODEL="auto"
      else
        info "Voor de beste vertaling kan RecipAI een eigen taalmodel draaien (llama.cpp met Gemma 4) dat het hele recept"
        info "in één keer vertaalt en de context snapt. De snelle vertaling staat er meteen; het taalmodel verfijnt hem."
        if [ "$GEHEUGEN_MB" -ge 15000 ] && [ "$KERNEN" -ge 4 ]; then
          info "Eenmalig ±7,1 GB ophalen (Gemma 4 12B); tijdens het vertalen ±8,5 GB geheugen. Alles blijft op deze server."
        else
          info "Eenmalig ±5 GB ophalen (Gemma 4 E4B); tijdens het vertalen ±6 GB geheugen. Alles blijft op deze server."
        fi
        if ja_nee "Beste vertaling met een eigen taalmodel?" "j"; then TAALMODEL="auto"; else TAALMODEL="uit"; fi
      fi
    else
      TAALMODEL="uit"
      info "Het taalmodel voor de beste vertaling heeft minstens 7 GB geheugen (een server met 8 GB) en 2 processorkernen nodig;"
      info "deze server heeft $(awk "BEGIN { printf \"%.1f\", $GEHEUGEN_MB / 1024 }") GB en $KERNEN kernen. De snelle vertaler blijft (en die is ook goed)."
    fi
  fi
fi
if [ "$TAALMODEL" = "uit" ]; then ok "Taalmodel voor de beste vertaling: nee"; else ok "Taalmodel voor de beste vertaling: ja ($TAALMODEL)"; fi

# Browserhulp: een eigen headless Chromium voor sites die een gewone aanvraag weigeren (±250 MB schijf, ±300 MB geheugen
# terwijl hij werkt). Gedraagt zich als een gewone Chrome: geen trucs tegen botdetectie, geen CAPTCHA's oplossen.
if [ -z "$BROWSERHULP" ]; then
  if [ -n "${CFG_BROWSERHULP:-}" ]; then
    BROWSERHULP="$CFG_BROWSERHULP"
  elif [ "$GEHEUGEN_MB" -ge 1500 ] || [ "$GEHEUGEN_MB" = 0 ]; then
    BROWSERHULP="ja"
  else
    BROWSERHULP="nee"
  fi
fi
ok "Browserhulp voor lastige sites: $BROWSERHULP"

# Foto's van een kookboek, PDF's en Word-bestanden lezen: OCR (PP-OCR via RapidOCR, ±150 MB schijf en ±700 MB
# geheugen terwijl hij leest) en Poppler/antiword. Alles op deze server; er gaat niets naar een dienst van anderen.
if [ -z "$LEZEN" ]; then
  if [ -n "${CFG_LEZEN:-}" ]; then
    LEZEN="$CFG_LEZEN"
  elif [ "$GEHEUGEN_MB" -ge 1200 ] || [ "$GEHEUGEN_MB" = 0 ]; then
    LEZEN="ja"
  else
    LEZEN="nee"
    info "Foto's lezen heeft minstens 1,2 GB geheugen nodig; PDF's met tekst en Word-bestanden lezen gaat wel."
  fi
fi
ok "Foto's van kookboeken lezen: $LEZEN"

if [ -z "$AUTOUPDATE" ]; then
  if ja_nee "Nieuwe versies automatisch van GitHub halen (elke 10 minuten)?" "j"; then AUTOUPDATE="ja"; else AUTOUPDATE="nee"; fi
fi
ok "Automatisch bijwerken: $AUTOUPDATE"

# ------------------------------------------------------------------ software

export DEBIAN_FRONTEND=noninteractive
APT_OPTS=(-y -q -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold -o DPkg::Lock::Timeout=300)

stap "Software installeren"
apt-get -o DPkg::Lock::Timeout=300 update -q >/dev/null || let_op "apt-get update gaf een waarschuwing; ik probeer het toch."
apt-get install "${APT_OPTS[@]}" ca-certificates curl git rsync ufw openssl ssl-cert python3 >/dev/null
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || fout "RecipAI heeft Python 3.10 of nieuwer nodig (gevonden: $(python3 -V 2>&1)). Gebruik Ubuntu 22.04 of nieuwer."
python3 -c 'import sqlite3, ssl, hashlib; hashlib.scrypt(b"x", salt=b"y", n=2, r=1, p=1)' 2>/dev/null \
  || fout "De Python van deze server mist sqlite3, ssl of scrypt."
if { [ "$VERTALEN" = "ja" ] || [ "$LEZEN" = "ja" ]; } && ! apt-get install "${APT_OPTS[@]}" python3-venv >/dev/null; then
  let_op "python3-venv installeren lukte niet; vertalen en foto's lezen blijven uit."
  VERTALEN="nee"
  LEZEN="nee"
fi
# PDF's (Poppler: pdftotext en pdftoppm) en oude Word-bestanden (antiword)
if ! apt-get install "${APT_OPTS[@]}" poppler-utils >/dev/null 2>&1; then
  let_op "poppler-utils installeren lukte niet; PDF's lezen gaat dan niet."
fi
apt-get install "${APT_OPTS[@]}" antiword >/dev/null 2>&1 || info "antiword is er niet; oude .doc-bestanden lezen gaat dan niet (.docx wel)."
ok "git, rsync, curl, UFW, Poppler, $(python3 -V 2>&1)"

if ! command -v nginx >/dev/null 2>&1; then
  if ! apt-get install "${APT_OPTS[@]}" nginx >/dev/null 2>&1; then
    # Zonder IPv6 kan Ubuntu's standaardsite (listen [::]:80) niet starten en blijft de installatie hangen.
    rm -f /etc/nginx/sites-enabled/default
    dpkg --configure -a >/dev/null 2>&1 || true
    apt-get install "${APT_OPTS[@]}" nginx >/dev/null || fout "nginx installeren is mislukt."
  fi
  ok "nginx geïnstalleerd"
else
  ok "nginx was er al (wordt gedeeld met de andere sites op deze server)"
fi
NGINX_VERSIE="$(nginx -v 2>&1 | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -n 1)"
info "nginx $NGINX_VERSIE"

if [ "$CLOUDFLARE" = "nee" ]; then
  apt-get install "${APT_OPTS[@]}" certbot >/dev/null
  ok "certbot (Let's Encrypt)"
fi

# ------------------------------------------------------------------ RecipAI ophalen

stap "RecipAI ophalen van GitHub"
mkdir -p "$(dirname "$BRON_DIR")"
if [ -d "$BRON_DIR/.git" ]; then
  git -C "$BRON_DIR" remote set-url origin "$REPO_URL"
  git -C "$BRON_DIR" fetch --depth 1 -q origin "$BRANCH" || fout "Kan $REPO_URL niet bereiken."
  git -C "$BRON_DIR" reset -q --hard FETCH_HEAD
  git -C "$BRON_DIR" clean -q -fdx
else
  rm -rf "$BRON_DIR"
  git clone -q --depth 1 --branch "$BRANCH" "$REPO_URL" "$BRON_DIR" || fout "Kan $REPO_URL niet clonen."
fi
VERSIE_COMMIT="$(git -C "$BRON_DIR" rev-parse --short HEAD)"
ok "Versie $VERSIE_COMMIT (branch $BRANCH)"

# ------------------------------------------------------------------ eigen poort (nooit die van een andere app)

poort_bezet() {
  local p="$1" a
  for a in $ANDERE_POORTEN 8765; do [ "$p" = "$a" ] && return 0; done
  ss -ltnH 2>/dev/null | awk '{print $4}' | grep -Eq "[:.]$p\$"
}
if [ -n "${API_POORT:-}" ]; then
  for a in $ANDERE_POORTEN 8765; do [ "$API_POORT" = "$a" ] && API_POORT=""; done
fi
if [ -n "${API_POORT:-}" ] && ! systemctl is-active --quiet "$NAAM-server" 2>/dev/null && poort_bezet "$API_POORT"; then API_POORT=""; fi
if [ -z "${API_POORT:-}" ]; then
  API_POORT=$EERSTE_POORT
  while poort_bezet "$API_POORT"; do API_POORT=$((API_POORT + 1)); done
fi
ok "Server-poort $API_POORT (alleen intern)"
BROWSER_POORT="${CFG_BROWSER_POORT:-}"
if [ -n "$BROWSER_POORT" ] && { [ "$BROWSER_POORT" = "$API_POORT" ] \
     || { ! systemctl is-active --quiet "$NAAM-browser" 2>/dev/null && poort_bezet "$BROWSER_POORT"; }; }; then
  BROWSER_POORT=""
fi
if [ -z "$BROWSER_POORT" ]; then
  BROWSER_POORT=$((API_POORT + 1))
  while poort_bezet "$BROWSER_POORT" || [ "$BROWSER_POORT" = "$API_POORT" ]; do BROWSER_POORT=$((BROWSER_POORT + 1)); done
fi
BROWSER_TOKEN="$(sed -n 's/^RECIPAI_BROWSER_TOKEN=//p' "$BROWSER_ENV" 2>/dev/null | head -n 1 || true)"
[ -n "$BROWSER_TOKEN" ] || BROWSER_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(30))')"

# Taalmodel: welk model past hier (geheugen, processorkernen, vrije schijfruimte), en een eigen poort en sleutel.
TAALMODEL_NAAM=""
if [ "$TAALMODEL" != "uit" ]; then
  if [ "$TAALMODEL" = "auto" ]; then
    TAALMODEL_NAAM="$(cd "$BRON_DIR/server" && python3 -m recipai taalmodel --kies --map "$TAALMODEL_DIR" 2>/dev/null || echo geen)"
  elif (cd "$BRON_DIR/server" && python3 -c 'import json, sys
m = json.load(open("recipai/taalmodel.json", encoding="utf-8"))
sys.exit(0 if any(x["naam"] == sys.argv[1] for x in m["modellen"]) else 1)' "$TAALMODEL"); then
    TAALMODEL_NAAM="$TAALMODEL"
  else
    fout "Onbekend taalmodel: $TAALMODEL (zie server/recipai/taalmodel.json)"
  fi
  if [ -z "$TAALMODEL_NAAM" ] || [ "$TAALMODEL_NAAM" = "geen" ]; then
    install -d -m 755 "$TAALMODEL_DIR"
    VRIJ_GB="$(df -Pm "$TAALMODEL_DIR" | awk 'NR == 2 { printf "%.1f", $4 / 1024 }')"
    let_op "Geen taalmodel neergezet: het kleinste model (Gemma 4 E4B) heeft 7 GB geheugen, 2 kernen en ±6,5 GB vrije schijfruimte nodig."
    info "Deze server: $(awk "BEGIN { printf \"%.1f\", $GEHEUGEN_MB / 1024 }") GB geheugen, $KERNEN kernen, $VRIJ_GB GB vrij in $(dirname "$TAALMODEL_DIR"). De snelle vertaler blijft."
    rmdir "$TAALMODEL_DIR" 2>/dev/null || true
    TAALMODEL_NAAM=""
  else
    ok "Taalmodel: $TAALMODEL_NAAM"
  fi
fi
TAALMODEL_POORT="${CFG_TAALMODEL_POORT:-}"
if [ -n "$TAALMODEL_POORT" ] && { [ "$TAALMODEL_POORT" = "$API_POORT" ] || [ "$TAALMODEL_POORT" = "$BROWSER_POORT" ] \
     || { ! systemctl is-active --quiet "$NAAM-taalmodel" 2>/dev/null && poort_bezet "$TAALMODEL_POORT"; }; }; then
  TAALMODEL_POORT=""
fi
if [ -z "$TAALMODEL_POORT" ]; then
  TAALMODEL_POORT=$((BROWSER_POORT + 1))
  while poort_bezet "$TAALMODEL_POORT" || [ "$TAALMODEL_POORT" = "$API_POORT" ] || [ "$TAALMODEL_POORT" = "$BROWSER_POORT" ]; do
    TAALMODEL_POORT=$((TAALMODEL_POORT + 1))
  done
fi
TAALMODEL_SLEUTEL="$(sed -n 's/^LLAMA_API_KEY=//p' "$TAALMODEL_ENV" 2>/dev/null | head -n 1 || true)"
[ -n "$TAALMODEL_SLEUTEL" ] || TAALMODEL_SLEUTEL="$(python3 -c 'import secrets; print(secrets.token_urlsafe(30))')"

# ------------------------------------------------------------------ instellingen bewaren

mkdir -p "$CONFIG_DIR"
{
  echo "# Instellingen van de installer van RecipAI. Pas aan en draai de installer opnieuw."
  printf 'CFG_DOMEIN=%q\n' "$DOMEIN"
  printf 'CFG_CLOUDFLARE=%q\n' "$CLOUDFLARE"
  printf 'CFG_EMAIL=%q\n' "$EMAIL"
  printf 'CFG_AUTOUPDATE=%q\n' "$AUTOUPDATE"
  printf 'CFG_REGISTRATIE=%q\n' "$REGISTRATIE"
  printf 'CFG_BRANCH=%q\n' "$BRANCH"
  printf 'CFG_BRON_DIR=%q\n' "$BRON_DIR"
  printf 'CFG_WEB_DIR=%q\n' "$WEB_DIR"
  printf 'CFG_DIENST_DIR=%q\n' "$DIENST_DIR"
  printf 'CFG_DATA_DIR=%q\n' "$DATA_DIR"
  printf 'CFG_API_POORT=%q\n' "$API_POORT"
  printf 'CFG_VENV_DIR=%q\n' "$VENV_DIR"
  printf 'CFG_KWALITEIT=%q\n' "$KWALITEIT"
  printf 'CFG_BROWSERHULP=%q\n' "$BROWSERHULP"
  printf 'CFG_LEZEN=%q\n' "$LEZEN"
  printf 'CFG_BROWSER_POORT=%q\n' "$BROWSER_POORT"
  printf 'CFG_TAALMODEL=%q\n' "${TAALMODEL:-uit}"
  printf 'CFG_TAALMODEL_NAAM=%q\n' "$TAALMODEL_NAAM"
  printf 'CFG_TAALMODEL_GEVRAAGD=%q\n' "${TAALMODEL_GEVRAAGD:-${CFG_TAALMODEL_GEVRAAGD:-0}}"
  printf 'CFG_TAALMODEL_POORT=%q\n' "$TAALMODEL_POORT"
  printf 'CFG_TAALMODEL_DIR=%q\n' "$TAALMODEL_DIR"
} > "$CONFIG"
chmod 600 "$CONFIG"

# systemd leest dit bestand letterlijk (geen aanhalingstekens nodig of gewenst).
umask 077
{
  echo "# Omgeving voor de RecipAI-server. Alleen leesbaar voor root."
  echo "RECIPAI_REGISTRATIE=$([ "$REGISTRATIE" = "ja" ] && echo open || echo dicht)"
  if [ "$AI" != "uit" ]; then
    echo "RECIPAI_AI_PROVIDER=$AI"
    [ -n "$AI_SLEUTEL" ] && echo "RECIPAI_AI_KEY=$AI_SLEUTEL"
    [ -n "$AI_URL" ] && echo "RECIPAI_AI_URL=$AI_URL"
    [ -n "$AI_MODEL" ] && echo "RECIPAI_AI_MODEL=$AI_MODEL"
  fi
  if [ "$VERTALEN" = "ja" ]; then
    echo "RECIPAI_TRANSLATE=lokaal"
    echo "RECIPAI_MODELLEN=$DATA_DIR/modellen"
    echo "RECIPAI_VERTALER_KWALITEIT=$KWALITEIT"
    echo "RECIPAI_VERTALER_MAX=$VERTALER_MAX"
  else
    echo "RECIPAI_TRANSLATE=uit"
  fi
  if [ "$BROWSERHULP" = "ja" ]; then
    echo "RECIPAI_BROWSER_URL=http://127.0.0.1:$BROWSER_POORT"
    echo "RECIPAI_BROWSER_TOKEN=$BROWSER_TOKEN"
  fi
  if [ -n "$TAALMODEL_NAAM" ]; then
    echo "RECIPAI_TAALMODEL_URL=http://127.0.0.1:$TAALMODEL_POORT"
    echo "RECIPAI_TAALMODEL_NAAM=$TAALMODEL_NAAM"
    echo "RECIPAI_TAALMODEL_SLEUTEL=$TAALMODEL_SLEUTEL"
  fi
} > "$ENV_FILE"
echo "RECIPAI_BROWSER_TOKEN=$BROWSER_TOKEN" > "$BROWSER_ENV"
echo "LLAMA_API_KEY=$TAALMODEL_SLEUTEL" > "$TAALMODEL_ENV"
umask 022
chmod 600 "$ENV_FILE" "$BROWSER_ENV" "$TAALMODEL_ENV"

# ------------------------------------------------------------------ update-script (ook gebruikt door de timer)

cat > "$UPDATE_BIN" <<'UPDATE_SCRIPT'
#!/usr/bin/env bash
# Haalt de nieuwste versie van RecipAI op van GitHub en zet die live.
#   recipai-update           alleen bijwerken als er iets nieuws is
#   recipai-update --forceer altijd opnieuw neerzetten
set -euo pipefail
# shellcheck disable=SC1091
. /etc/recipai/config
FORCEER=0
[ "${1:-}" = "--forceer" ] && FORCEER=1
BRON="$CFG_BRON_DIR"
WEB="$CFG_WEB_DIR"
DIENST="$CFG_DIENST_DIR"
exec 9>/run/recipai-update.lock
flock -n 9 || { echo "Er loopt al een update."; exit 0; }

oud="$(git -C "$BRON" rev-parse HEAD 2>/dev/null || echo geen)"
git -C "$BRON" fetch --depth 1 -q origin "$CFG_BRANCH"
nieuw="$(git -C "$BRON" rev-parse FETCH_HEAD)"
if [ "$oud" = "$nieuw" ] && [ "$FORCEER" = 0 ] && [ -f "$WEB/index.html" ] && [ -d "$DIENST/recipai" ]; then
  exit 0
fi
git -C "$BRON" reset -q --hard FETCH_HEAD
git -C "$BRON" clean -q -fdx

# Eerst dit script zelf bijwerken (het staat in install.sh) en dan meteen de nieuwe versie draaien, zodat nieuwe
# stappen al bij deze update meedoen. Alleen als het nieuwe script geldig is; anders gaat de oude versie gewoon door.
if [ -z "${RECIPAI_UPDATE_OPNIEUW:-}" ]; then
  ZELF="$(readlink -f "$0" 2>/dev/null || echo "$0")"
  begin="$(grep -n "^cat > \"\$UPDATE_BIN\" <<'UPDATE_SCRIPT'\$" "$BRON/install.sh" | head -n 1 | cut -d: -f1 || true)"
  eind=""
  [ -n "$begin" ] && eind="$(awk -v s="$begin" 'NR > s && /^UPDATE_SCRIPT$/ { print NR; exit }' "$BRON/install.sh")"
  if [ -n "$eind" ] && [ -f "$ZELF" ]; then
    sed -n "$((begin + 1)),$((eind - 1))p" "$BRON/install.sh" > "$ZELF.nieuw"
    if [ -s "$ZELF.nieuw" ] && bash -n "$ZELF.nieuw" && ! cmp -s "$ZELF.nieuw" "$ZELF"; then
      chmod 755 "$ZELF.nieuw"
      mv -f "$ZELF.nieuw" "$ZELF"
      echo "recipai-update zelf bijgewerkt."
      exec env RECIPAI_UPDATE_OPNIEUW=1 "$ZELF" --forceer
    fi
    rm -f "$ZELF.nieuw"
  fi
fi

# Eerst controleren of de server-code klopt; anders zetten we niets live.
if ! find "$BRON/server/recipai" -name '*.py' -print0 | xargs -0 python3 -c '
import ast, sys
for f in sys.argv[1:]:
    ast.parse(open(f, encoding="utf-8").read(), f)
' ; then
  echo "De nieuwe versie bevat een fout in de server-code; de oude versie blijft draaien." >&2
  exit 1
fi

# Website: alleen wat de browser nodig heeft.
[ -f "$BRON/web/index.html" ] || { echo "web/index.html ontbreekt in de repo; niets veranderd." >&2; exit 1; }
mkdir -p "$WEB"
rsync -a --delete --exclude versie.json --chmod=D755,F644 "$BRON/web/" "$WEB/"
# Welke versie dit is: een app die al (uren) open staat, ziet zo dat er een nieuwe is en ververst zichzelf.
printf '{"versie": "%s"}\n' "$(git -C "$BRON" rev-parse --short=12 HEAD 2>/dev/null || date +%s)" > "$WEB/versie.json.nieuw"
mv -f "$WEB/versie.json.nieuw" "$WEB/versie.json"
chmod 644 "$WEB/versie.json"
chown -R root:root "$WEB"

# Server bijwerken en herstarten als de code veranderd is.
mkdir -p "$DIENST"
if ! diff -rq "$BRON/server/recipai" "$DIENST/recipai" >/dev/null 2>&1; then
  rsync -a --delete --chmod=D755,F644 --exclude '__pycache__' "$BRON/server/recipai/" "$DIENST/recipai/"
  chown -R root:root "$DIENST"
  if systemctl is-active --quiet recipai-browser 2>/dev/null; then systemctl restart recipai-browser; fi
  if systemctl is-active --quiet recipai-server 2>/dev/null; then
    systemctl restart recipai-server
    echo "Server herstart."
  fi
fi

# De eigen vertaler: nieuwe versies van zijn onderdelen installeren als de lijst veranderd is.
VENV="${CFG_VENV_DIR:-/opt/recipai/venv}"
EISEN="$BRON/server/requirements-vertaler.txt"
if [ -x "$VENV/bin/pip" ] && [ -f "$EISEN" ]; then
  eisen_h="$(sha256sum "$EISEN" | cut -d ' ' -f 1)"
  if [ "$eisen_h" != "$(cat "$VENV/.eisen" 2>/dev/null || true)" ]; then
    if PIP_ROOT_USER_ACTION=ignore "$VENV/bin/pip" install -q --disable-pip-version-check --no-cache-dir --only-binary=:all: -r "$EISEN"; then
      echo "$eisen_h" > "$VENV/.eisen"
      if systemctl is-active --quiet recipai-server 2>/dev/null; then systemctl restart recipai-server; fi
      echo "Vertaler bijgewerkt."
    else
      echo "Let op: de vertaler bijwerken lukte niet; de vorige versie blijft draaien." >&2
    fi
  fi
fi
EISEN_B="$BRON/server/requirements-browser.txt"
if [ "${CFG_BROWSERHULP:-nee}" = "ja" ] && [ -x "$VENV/bin/pip" ] && [ -f "$EISEN_B" ]; then
  eisen_h="$(sha256sum "$EISEN_B" | cut -d ' ' -f 1)"
  if [ "$eisen_h" != "$(cat "$VENV/.eisen-browser" 2>/dev/null || true)" ]; then
    if PIP_ROOT_USER_ACTION=ignore "$VENV/bin/pip" install -q --disable-pip-version-check --no-cache-dir --only-binary=:all: -r "$EISEN_B" \
       && PLAYWRIGHT_BROWSERS_PATH=/opt/recipai/browsers "$VENV/bin/python3" -m playwright install --with-deps --only-shell chromium >/dev/null 2>&1; then
      chmod -R a+rX /opt/recipai/browsers
      echo "$eisen_h" > "$VENV/.eisen-browser"
      if systemctl is-active --quiet recipai-browser 2>/dev/null; then systemctl restart recipai-browser; fi
      echo "Browserhulp bijgewerkt."
    else
      echo "Let op: de browserhulp bijwerken lukte niet; de vorige versie blijft draaien." >&2
    fi
  fi
fi
# Foto's, PDF's en Word-bestanden lezen (sinds update 2): onderdelen installeren als de lijst nieuw of veranderd is.
# Ook op servers van vóór update 2 (geen CFG_LEZEN): dan aan als er genoeg geheugen is.
GEHEUGEN_MB="$(awk '/^MemTotal:/ { print int($2 / 1024) }' /proc/meminfo 2>/dev/null || echo 0)"
LEZEN="${CFG_LEZEN:-}"
if [ -z "$LEZEN" ]; then
  if [ "$GEHEUGEN_MB" -ge 1200 ]; then LEZEN="ja"; else LEZEN="nee"; fi
fi
if ! command -v pdftotext >/dev/null 2>&1 || ! command -v antiword >/dev/null 2>&1; then
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q -o DPkg::Lock::Timeout=120 poppler-utils antiword >/dev/null 2>&1 \
    || DEBIAN_FRONTEND=noninteractive apt-get install -y -q -o DPkg::Lock::Timeout=120 poppler-utils >/dev/null 2>&1 || true
fi
EISEN_L="$BRON/server/requirements-lezen.txt"
if [ "$LEZEN" = "ja" ] && [ -x "$VENV/bin/pip" ] && [ -f "$EISEN_L" ]; then
  eisen_h="$(sha256sum "$EISEN_L" | cut -d ' ' -f 1)"
  if [ "$eisen_h" != "$(cat "$VENV/.eisen-lezen" 2>/dev/null || true)" ]; then
    if PIP_ROOT_USER_ACTION=ignore "$VENV/bin/pip" install -q --disable-pip-version-check --no-cache-dir --only-binary=:all: -r "$EISEN_L" \
       && (cd "$DIENST" && "$VENV/bin/python3" -m recipai bestand --test >/dev/null 2>&1); then
      echo "$eisen_h" > "$VENV/.eisen-lezen"
      grep -q '^CFG_LEZEN=' /etc/recipai/config || echo "CFG_LEZEN=ja" >> /etc/recipai/config
      if systemctl is-active --quiet recipai-server 2>/dev/null; then systemctl restart recipai-server; fi
      echo "Foto's lezen bijgewerkt."
    else
      echo "Let op: de onderdelen voor foto's lezen installeren lukte niet; draai de installer opnieuw." >&2
    fi
  fi
fi
# nginx: uploads van foto's en bestanden mogen groter zijn (sinds update 2). Alleen in ons eigen bestand, en alleen
# als nginx het daarna goedkeurt; anders blijft het oude bestand staan.
SITE="/etc/nginx/sites-available/recipai"
if [ -f "$SITE" ] && grep -q "Gemaakt door de installer van RecipAI" "$SITE" && ! grep -q "location = /api/bestand" "$SITE" \
   && command -v nginx >/dev/null 2>&1; then
  cp "$SITE" "$SITE.voor-bestand"
  awk '
    /^    location \/api\/ \{/ && !klaar {
      blok = $0 "\n"; in_blok = 1; next
    }
    in_blok {
      blok = blok $0 "\n"
      if ($0 ~ /^    \}/) {
        nieuw = blok
        sub(/location \/api\/ \{/, "location = /api/bestand {", nieuw)
        sub(/burst=40/, "burst=10", nieuw)
        sub(/nodelay;\n/, "nodelay;\n        client_max_body_size 40m;\n        client_body_timeout 120s;\n", nieuw)
        printf "%s\n%s", nieuw, blok
        in_blok = 0; klaar = 1
      }
      next
    }
    { print }
  ' "$SITE.voor-bestand" > "$SITE"
  if nginx -t >/dev/null 2>&1; then
    systemctl reload nginx >/dev/null 2>&1 || true
    rm -f "$SITE.voor-bestand"
    echo "nginx: grotere uploads voor foto's en bestanden."
  else
    mv "$SITE.voor-bestand" "$SITE"
    echo "Let op: nginx bijwerken lukte niet; draai de installer opnieuw voor het uploaden van foto's." >&2
  fi
fi
# Het taalmodel: een nieuwe llama-server of een nieuw model als de vastgepinde lijst in de repo veranderd is.
# (De eerste keer ophalen doet de installer; die schrijft ook .manifest.)
TM_DIR="${CFG_TAALMODEL_DIR:-/opt/recipai/taalmodel}"
if [ -n "${CFG_TAALMODEL_NAAM:-}" ] && [ -f "$DIENST/recipai/taalmodel.json" ] && [ -f "$TM_DIR/.manifest" ]; then
  man_h="$(sha256sum "$DIENST/recipai/taalmodel.json" | cut -d ' ' -f 1)"
  if [ "$man_h" != "$(cat "$TM_DIR/.manifest" 2>/dev/null || true)" ]; then
    if (cd "$DIENST" && python3 -m recipai taalmodel --haal "$CFG_TAALMODEL_NAAM" --map "$TM_DIR"); then
      echo "$man_h" > "$TM_DIR/.manifest"
      if systemctl is-active --quiet recipai-taalmodel 2>/dev/null; then systemctl restart recipai-taalmodel; fi
      echo "Taalmodel bijgewerkt."
    else
      echo "Let op: het taalmodel bijwerken lukte niet; de vorige versie blijft draaien." >&2
    fi
  fi
fi
echo "RecipAI bijgewerkt naar $(git -C "$BRON" rev-parse --short HEAD)."

UPDATE_SCRIPT
chmod 755 "$UPDATE_BIN"

# Kort beheercommando: sudo recipai gebruikers | wachtwoord EMAIL | verwijder-gebruiker EMAIL | backup
cat > "$BEHEER_BIN" <<'BEHEER'
#!/usr/bin/env bash
# Beheer van RecipAI.
#   sudo recipai gebruikers                 alle accounts
#   sudo recipai wachtwoord iemand@x.nl     nieuw wachtwoord voor een account
#   sudo recipai verwijder-gebruiker iemand@x.nl
#   sudo recipai backup                     nu meteen een back-up
#   sudo recipai logboek                    meekijken in het logboek van de server
#   sudo recipai vertaler                   welke taalmodellen de vertaler heeft
#   sudo recipai vertaler haal alles        alle talen alvast ophalen (anders: zodra nodig)
#   sudo recipai vertaal "Une phrase."      de vertaler proberen
#   sudo recipai lees https://...           een receptpagina uitlezen zoals de app (ook via browserhulp en archief)
#   sudo recipai taalmodel                  hoe het taalmodel van de beste vertaling ervoor staat
#   sudo recipai vertaal --beste "..."      het taalmodel proberen
#   sudo recipai bestand foto.jpg ...       een recept uit foto's, PDF of Word lezen zoals de app (--test: zelftest)
set -euo pipefail
# shellcheck disable=SC1091
. /etc/recipai/config
DB="$CFG_DATA_DIR/recipai.db"
PY="${CFG_VENV_DIR:-/opt/recipai/venv}/bin/python3"
[ -x "$PY" ] || PY="/usr/bin/python3"
run() {
  cd "$CFG_DIENST_DIR" && runuser -u recipai -- env RECIPAI_MODELLEN="$CFG_DATA_DIR/modellen" \
    RECIPAI_VERTALER_KWALITEIT="${CFG_KWALITEIT:-hoog}" \
    RECIPAI_TAALMODEL_URL="$(sed -n 's/^RECIPAI_TAALMODEL_URL=//p' /etc/recipai/env | head -n 1)" \
    RECIPAI_TAALMODEL_SLEUTEL="$(sed -n 's/^RECIPAI_TAALMODEL_SLEUTEL=//p' /etc/recipai/env | head -n 1)" \
    "$PY" -m recipai "$@"
}
case "${1:-}" in
  gebruikers|users) run gebruikers --db "$DB" ;;
  wachtwoord|password) [ -n "${2:-}" ] || { echo "Gebruik: recipai wachtwoord EMAIL"; exit 1; }; run wachtwoord --db "$DB" --email "$2" ;;
  verwijder-gebruiker) [ -n "${2:-}" ] || { echo "Gebruik: recipai verwijder-gebruiker EMAIL"; exit 1; }; run verwijder-gebruiker --db "$DB" --email "$2" ;;
  backup) systemctl start recipai-backup.service && find /var/backups/recipai -name "recipai-*.db" -newermt "-5 minutes" ;;
  logboek|log) journalctl -u recipai-server -f ;;
  vertaler|modellen)
    if [ "${2:-}" = "haal" ]; then
      shift 2
      [ $# -gt 0 ] || set -- kern
      run modellen --haal "$@"
    else
      run modellen
    fi ;;
  vertaal) shift; run vertaal "$@" ;;
  bestand)
    shift
    if [ "${1:-}" = "--test" ] || [ $# -eq 0 ]; then run bestand "$@"; exit $?; fi
    # De bestanden even neerzetten waar de gebruiker recipai ze kan lezen
    TMPD="$(mktemp -d)"
    trap 'rm -rf "$TMPD"' EXIT
    chmod 755 "$TMPD"
    KOPIE=()
    for f in "$@"; do cp -- "$f" "$TMPD/" && KOPIE+=("$TMPD/$(basename -- "$f")"); done
    chmod 644 "$TMPD"/*
    run bestand "${KOPIE[@]}" ;;
  lees)
    shift
    BURL="$(sed -n 's/^RECIPAI_BROWSER_URL=//p' /etc/recipai/env | head -n 1)"
    BTOK="$(sed -n 's/^RECIPAI_BROWSER_TOKEN=//p' /etc/recipai/env | head -n 1)"
    cd "$CFG_DIENST_DIR" && runuser -u recipai -- env RECIPAI_BROWSER_URL="$BURL" RECIPAI_BROWSER_TOKEN="$BTOK" "$PY" -m recipai lees "$@" ;;
  taalmodel)
    if systemctl is-active --quiet recipai-taalmodel 2>/dev/null; then
      echo "Het taalmodel draait (${CFG_TAALMODEL_NAAM:-?}, poort ${CFG_TAALMODEL_POORT:-?})."
    elif [ -n "${CFG_TAALMODEL_NAAM:-}" ]; then
      echo "Het taalmodel draait niet. Kijk met: journalctl -u recipai-taalmodel"
    else
      echo "Het taalmodel staat uit. Aanzetten: draai de installer opnieuw met --vertaler-kwaliteit beste"
    fi
    cd "$CFG_DIENST_DIR" && python3 -m recipai taalmodel --map "${CFG_TAALMODEL_DIR:-/opt/recipai/taalmodel}" ;;
  *) sed -n '3,13p' "$0" ;;
esac
BEHEER
chmod 755 "$BEHEER_BIN"

stap "RecipAI neerzetten"
"$UPDATE_BIN" --forceer | sed 's/^/  /'
ok "Website in $WEB_DIR, server in $DIENST_DIR"

# ------------------------------------------------------------------ server

stap "RecipAI-server"
if ! id -u "$DIENST_GEBRUIKER" >/dev/null 2>&1; then
  useradd --system --home-dir "$DATA_DIR" --no-create-home --shell /usr/sbin/nologin "$DIENST_GEBRUIKER"
fi
install -d -m 700 -o "$DIENST_GEBRUIKER" -g "$DIENST_GEBRUIKER" "$DATA_DIR" "$BACKUP_DIR"

# Een eigen Python-omgeving voor de vertaler (ctranslate2, sentencepiece) en de browserhulp (Playwright + Chromium).
PY_BIN="/usr/bin/python3"
VENV_OK=0
VERTALER_OK=0
BROWSER_OK=0
LEZEN_OK=0
pip_in_venv() {
  PIP_ROOT_USER_ACTION=ignore "$VENV_DIR/bin/pip" install -q --disable-pip-version-check --no-cache-dir --only-binary=:all: "$@"
}
if [ "$VERTALEN" = "ja" ] || [ "$BROWSERHULP" = "ja" ] || [ "$LEZEN" = "ja" ]; then
  SYS_PY="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
  VENV_PY="$("$VENV_DIR/bin/python3" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true)"
  if [ "$VENV_PY" != "$SYS_PY" ]; then
    rm -rf "$VENV_DIR"
    python3 -m venv "$VENV_DIR" || let_op "Een eigen Python-omgeving maken lukte niet."
  fi
  [ -x "$VENV_DIR/bin/pip" ] && VENV_OK=1
fi

# De eigen vertaler: ctranslate2 en sentencepiece, plus de taalmodellen
# (OPUS-MT van de Universiteit van Helsinki, omgezet en gecontroleerd in de release van RecipAI zelf).
if [ "$VERTALEN" = "ja" ] && [ "$VENV_OK" = 1 ]; then
  stap "Eigen vertaler"
  EISEN="$BRON_DIR/server/requirements-vertaler.txt"
  if pip_in_venv -r "$EISEN" && "$VENV_DIR/bin/python3" -c 'import ctranslate2, sentencepiece' >/dev/null 2>&1; then
    sha256sum "$EISEN" | cut -d ' ' -f 1 > "$VENV_DIR/.eisen"
    VERTALER_OK=1
    PY_BIN="$VENV_DIR/bin/python3"
    ok "Vertaler geïnstalleerd in $VENV_DIR"
  else
    let_op "De onderdelen van de vertaler installeren lukte niet; RecipAI werkt gewoon, alleen zonder vertalen."
  fi
elif [ "$VERTALEN" = "ja" ]; then
  let_op "Zonder eigen Python-omgeving geen vertaler; RecipAI werkt gewoon, alleen zonder vertalen."
fi

# Foto's lezen: PP-OCR (de modellen zitten in het pakket rapidocr) op onnxruntime, met OpenCV voor het rechtzetten.
if [ "$LEZEN" = "ja" ] && [ "$VENV_OK" = 1 ]; then
  stap "Foto's, PDF's en Word-bestanden lezen"
  EISEN_L="$BRON_DIR/server/requirements-lezen.txt"
  if pip_in_venv -r "$EISEN_L" && "$VENV_DIR/bin/python3" -c 'import rapidocr, onnxruntime, cv2' >/dev/null 2>&1; then
    sha256sum "$EISEN_L" | cut -d ' ' -f 1 > "$VENV_DIR/.eisen-lezen"
    if (cd "$DIENST_DIR" && "$VENV_DIR/bin/python3" -m recipai bestand --test) 2>&1 | sed 's/^/  /'; then
      LEZEN_OK=1
      PY_BIN="$VENV_DIR/bin/python3"
      ok "Foto's lezen werkt (alles op deze server)"
    else
      let_op "Foto's lezen werkt nog niet goed (zie hierboven); PDF's met tekst en Word-bestanden lezen gaat wel."
    fi
  else
    let_op "De onderdelen voor foto's lezen installeren lukte niet; PDF's met tekst en Word-bestanden lezen gaat wel."
  fi
fi

# De browserhulp: Playwright met de headless versie van Chromium, als eigen dienst onder een eigen gebruiker.
if [ "$BROWSERHULP" = "ja" ] && [ "$VENV_OK" = 1 ]; then
  stap "Browserhulp (headless Chromium)"
  EISEN_B="$BRON_DIR/server/requirements-browser.txt"
  if pip_in_venv -r "$EISEN_B" \
     && PLAYWRIGHT_BROWSERS_PATH="$BROWSERS_DIR" "$VENV_DIR/bin/python3" -m playwright install --with-deps --only-shell chromium \
        > /tmp/recipai-playwright.log 2>&1; then
    sha256sum "$EISEN_B" | cut -d ' ' -f 1 > "$VENV_DIR/.eisen-browser"
    chmod -R a+rX "$BROWSERS_DIR"
    if ! id -u "$BROWSER_GEBRUIKER" >/dev/null 2>&1; then
      useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$BROWSER_GEBRUIKER"
    fi
    BROWSER_OK=1
    ok "Chromium staat klaar in $BROWSERS_DIR"
  else
    tail -n 15 /tmp/recipai-playwright.log 2>/dev/null | sed 's/^/  /'
    let_op "De browserhulp installeren lukte niet; RecipAI werkt gewoon, alleen zonder hulp bij lastige sites."
  fi
fi
if [ "$VERTALER_OK" = 1 ]; then
  install -d -m 700 -o "$DIENST_GEBRUIKER" -g "$DIENST_GEBRUIKER" "$DATA_DIR/modellen"
  KERN_ARGS=(--haal kern)
  [ "$KWALITEIT" = "snel" ] && KERN_ARGS+=(--snel)
  info "Taalmodellen ophalen (eenmalig, dit duurt even)..."
  if (cd "$DIENST_DIR" && runuser -u "$DIENST_GEBRUIKER" -- env RECIPAI_MODELLEN="$DATA_DIR/modellen" \
        "$PY_BIN" -m recipai modellen "${KERN_ARGS[@]}") 2>&1 | sed 's/^/  /'; then
    ok "Taalmodellen in $DATA_DIR/modellen (minder gangbare talen volgen vanzelf)"
  else
    let_op "Niet alle taalmodellen zijn opgehaald; de server haalt ze later zelf op zodra ze nodig zijn."
  fi
fi

# Het taalmodel voor de beste vertaling: llama.cpp en een open model uit de release van RecipAI zelf (elk stuk met
# SHA-256 gecontroleerd), als eigen dienst onder een eigen gebruiker, alleen bereikbaar op 127.0.0.1 en met een sleutel.
TAALMODEL_OK=0
if [ -n "$TAALMODEL_NAAM" ] && [ "$VERTALER_OK" = 1 ]; then
  stap "Taalmodel voor de beste vertaling ($TAALMODEL_NAAM)"
  install -d -m 755 "$TAALMODEL_DIR"
  if [ -n "${CFG_TAALMODEL_NAAM:-}" ] && [ "$CFG_TAALMODEL_NAAM" != "$TAALMODEL_NAAM" ]; then
    # Een ander model dan nu draait (bijv. Gemma 3 12B -> Gemma 4): de dienst eerst stilzetten, zodat het oude model
    # zo nodig plaats kan maken voor het nieuwe. Hij start straks weer, met het nieuwe model.
    systemctl stop "$NAAM-taalmodel.service" >/dev/null 2>&1 || true
  fi
  info "llama.cpp en het model ophalen (eenmalig; een onderbroken download gaat later verder)..."
  if (cd "$DIENST_DIR" && python3 -m recipai taalmodel --haal "$TAALMODEL_NAAM" --map "$TAALMODEL_DIR") 2>&1 | sed 's/^/  /' \
     && LD_LIBRARY_PATH="$TAALMODEL_DIR/llama" "$TAALMODEL_DIR/llama/llama-server" --version >/dev/null 2>&1; then
    sha256sum "$DIENST_DIR/recipai/taalmodel.json" | cut -d ' ' -f 1 > "$TAALMODEL_DIR/.manifest"
    if ! id -u "$TAALMODEL_GEBRUIKER" >/dev/null 2>&1; then
      useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$TAALMODEL_GEBRUIKER"
    fi
    TAALMODEL_OK=1
    ok "llama.cpp en $TAALMODEL_NAAM staan klaar in $TAALMODEL_DIR"
  else
    let_op "Het taalmodel installeren lukte niet; RecipAI vertaalt gewoon met de snelle vertaler."
  fi
fi
if [ "$TAALMODEL_OK" = 0 ]; then
  sed -i '/^RECIPAI_TAALMODEL_/d' "$ENV_FILE"
  sed -i "s/^CFG_TAALMODEL_NAAM=.*/CFG_TAALMODEL_NAAM=''/" "$CONFIG"
  if [ "$TAALMODEL" = "uit" ]; then rm -rf "$TAALMODEL_DIR"; else rmdir "$TAALMODEL_DIR" 2>/dev/null || true; fi
fi
cat > "/etc/systemd/system/$NAAM-server.service" <<UNIT
[Unit]
Description=RecipAI: recepten uitlezen, accounts en delen
After=network-online.target
Wants=network-online.target

[Service]
User=$DIENST_GEBRUIKER
Group=$DIENST_GEBRUIKER
WorkingDirectory=$DIENST_DIR
EnvironmentFile=-$ENV_FILE
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=PYTHONUNBUFFERED=1
ExecStart=$PY_BIN -m recipai serveer --db $DATA_DIR/recipai.db --adres 127.0.0.1 --poort $API_POORT
Restart=on-failure
RestartSec=3
UMask=0077
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
PrivateDevices=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
ReadWritePaths=$DATA_DIR

[Install]
WantedBy=multi-user.target
UNIT
if [ "$BROWSER_OK" = 1 ]; then
  cat > "/etc/systemd/system/$NAAM-browser.service" <<UNIT
[Unit]
Description=RecipAI: browserhulp (headless Chromium voor sites die een gewone aanvraag weigeren)
After=network-online.target
Wants=network-online.target

[Service]
User=$BROWSER_GEBRUIKER
Group=$BROWSER_GEBRUIKER
WorkingDirectory=$DIENST_DIR
EnvironmentFile=$BROWSER_ENV
Environment=PLAYWRIGHT_BROWSERS_PATH=$BROWSERS_DIR
Environment=HOME=/tmp
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=PYTHONUNBUFFERED=1
ExecStart=$VENV_DIR/bin/python3 -m recipai browserhulp --poort $BROWSER_POORT
Restart=on-failure
RestartSec=3
UMask=0077
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX AF_NETLINK
MemoryMax=1500M
TasksMax=512
Nice=5

[Install]
WantedBy=multi-user.target
UNIT
else
  systemctl disable --now "$NAAM-browser.service" >/dev/null 2>&1 || true
  rm -f "/etc/systemd/system/$NAAM-browser.service"
fi
if [ "$TAALMODEL_OK" = 1 ]; then
  MODEL_MB=$(( $(stat -c %s "$TAALMODEL_DIR/$TAALMODEL_NAAM.gguf") / 1000000 ))
  DRAADJES="$KERNEN"
  if [ "$KERNEN" -ge 4 ]; then DRAADJES=$((KERNEN - 1)); fi  # één kern vrij voor de andere apps
  # Zuinig met geheugen: geen extra cache van oude vragen (--cache-ram 0). Onder 16 GB ook de gewichten niet herschikken
  # (--no-repack): dan blijven ze in het modelbestand, dat het systeem kan vrijgeven als het krap wordt. Gemeten in het
  # lab: Gemma 4 E4B gebruikt dan ±0,5 GB eigen geheugen in plaats van ±3 GB, en is maar een paar procent trager.
  LLAMA_ZUINIG="--cache-ram 0"
  if [ "$GEHEUGEN_MB" -lt 15000 ]; then LLAMA_ZUINIG="$LLAMA_ZUINIG --no-repack"; fi
  cat > "/etc/systemd/system/$NAAM-taalmodel.service" <<UNIT
[Unit]
Description=RecipAI: taalmodel voor de beste vertaling (llama.cpp, alleen intern)
After=network.target

[Service]
User=$TAALMODEL_GEBRUIKER
Group=$TAALMODEL_GEBRUIKER
EnvironmentFile=$TAALMODEL_ENV
Environment=LD_LIBRARY_PATH=$TAALMODEL_DIR/llama
ExecStart=$TAALMODEL_DIR/llama/llama-server --model $TAALMODEL_DIR/$TAALMODEL_NAAM.gguf --host 127.0.0.1 --port $TAALMODEL_POORT --ctx-size 8192 --parallel 1 --threads $DRAADJES $LLAMA_ZUINIG --jinja --no-webui --no-slots
Restart=on-failure
RestartSec=5
Nice=10
CPUWeight=20
IOWeight=20
MemoryMax=$((MODEL_MB + 3000))M
UMask=0077
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
PrivateDevices=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX

[Install]
WantedBy=multi-user.target
UNIT
else
  systemctl disable --now "$NAAM-taalmodel.service" >/dev/null 2>&1 || true
  rm -f "/etc/systemd/system/$NAAM-taalmodel.service"
fi
cat > "/etc/systemd/system/$NAAM-backup.service" <<UNIT
[Unit]
Description=Back-up van de RecipAI-database

[Service]
Type=oneshot
User=$DIENST_GEBRUIKER
Group=$DIENST_GEBRUIKER
WorkingDirectory=$DIENST_DIR
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=/usr/bin/python3 -m recipai backup --db $DATA_DIR/recipai.db --map $BACKUP_DIR --bewaar 14
UMask=0077
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=$DATA_DIR $BACKUP_DIR
UNIT
cat > "/etc/systemd/system/$NAAM-backup.timer" <<UNIT
[Unit]
Description=Elke nacht een back-up van de RecipAI-database

[Timer]
OnCalendar=*-*-* 04:15:00
RandomizedDelaySec=30min
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
if [ "$BROWSER_OK" = 1 ]; then
  systemctl enable "$NAAM-browser.service" >/dev/null 2>&1
  systemctl restart "$NAAM-browser.service"
fi
if [ "$TAALMODEL_OK" = 1 ]; then
  systemctl enable "$NAAM-taalmodel.service" >/dev/null 2>&1
  systemctl restart "$NAAM-taalmodel.service"
fi
systemctl enable "$NAAM-server.service" >/dev/null 2>&1
systemctl restart "$NAAM-server.service"
systemctl enable --now "$NAAM-backup.timer" >/dev/null 2>&1
DIENST_OK=0
STATUS=""
for _ in 1 2 3 4 5 6 7 8 9 10; do
  if STATUS="$(curl -fsS --max-time 2 "http://127.0.0.1:$API_POORT/api/status" 2>/dev/null)"; then DIENST_OK=1; break; fi
  sleep 1
done
if [ "$DIENST_OK" = 1 ]; then
  ok "Server draait (poort $API_POORT, alleen intern bereikbaar)"
  if printf '%s' "$STATUS" | grep -q '"ai": true'; then ok "AI-hulp staat aan"; fi
  if printf '%s' "$STATUS" | grep -q '"translate": true'; then ok "Vertalen staat aan (eigen vertaler, kwaliteit $KWALITEIT)"; fi
  if printf '%s' "$STATUS" | grep -q '"ocr": true'; then ok "Foto's, PDF's en Word-bestanden lezen staat aan"; fi
  if [ "$BROWSER_OK" = 1 ]; then
    if curl -fsS --max-time 5 "http://127.0.0.1:$BROWSER_POORT/status" >/dev/null 2>&1; then
      ok "Browserhulp draait (poort $BROWSER_POORT, alleen intern)"
    else
      let_op "De browserhulp reageert niet. Kijk met: journalctl -u $NAAM-browser"
    fi
  fi
  if [ "$TAALMODEL_OK" = 1 ]; then
    info "Taalmodel laden..."
    TM_KLAAR=0
    for _ in $(seq 1 90); do
      if curl -fsS --max-time 2 "http://127.0.0.1:$TAALMODEL_POORT/health" 2>/dev/null | grep -q '"ok"'; then TM_KLAAR=1; break; fi
      sleep 2
    done
    if [ "$TM_KLAAR" = 1 ]; then
      ok "Taalmodel draait ($TAALMODEL_NAAM, poort $TAALMODEL_POORT, alleen intern): vertalingen worden verfijnd"
    else
      let_op "Het taalmodel reageert (nog) niet. Kijk met: journalctl -u $NAAM-taalmodel"
    fi
  fi
  ok "Elke nacht een back-up in $BACKUP_DIR (14 dagen bewaard)"
else
  let_op "De server reageert niet. Kijk met: journalctl -u $NAAM-server"
fi

# ------------------------------------------------------------------ certificaten en nginx

stap "Webserver (nginx) instellen voor $DOMEIN"
mkdir -p "$ACME_DIR" "$SSL_DIR"
chmod 755 "$ACME_DIR"

HEEFT_IPV6=0
[ -e /proc/net/if_inet6 ] && HEEFT_IPV6=1

versie_minstens() { [ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -n 1)" = "$2" ]; }

cloudflare_ips() {
  local v4 v6
  v4="$(curl -fsS --max-time 10 https://www.cloudflare.com/ips-v4 2>/dev/null || true)"
  v6="$(curl -fsS --max-time 10 https://www.cloudflare.com/ips-v6 2>/dev/null || true)"
  if ! printf '%s' "$v4" | grep -q '/'; then
    v4="173.245.48.0/20 103.21.244.0/22 103.22.200.0/22 103.31.4.0/22 141.101.64.0/18 108.162.192.0/18 190.93.240.0/20 188.114.96.0/20 197.234.240.0/22 198.41.128.0/17 162.158.0.0/15 104.16.0.0/13 104.24.0.0/14 172.64.0.0/13 131.0.72.0/22"
  fi
  if ! printf '%s' "$v6" | grep -q '/'; then
    v6="2400:cb00::/32 2606:4700::/32 2803:f800::/32 2405:b500::/32 2405:8100::/32 2a06:98c0::/29 2c0f:f248::/32"
  fi
  printf '%s\n%s\n' "$v4" "$v6" | tr ' ' '\n' | grep '/'
}

eigen_certificaat() {  # zelfondertekend certificaat (10 jaar) voor Cloudflare "Full"
  local crt="$SSL_DIR/$DOMEIN.crt" key="$SSL_DIR/$DOMEIN.key"
  if [ ! -s "$crt" ] || ! openssl x509 -checkend 2592000 -noout -in "$crt" >/dev/null 2>&1; then
    openssl req -x509 -nodes -newkey rsa:2048 -days 3650 \
      -keyout "$key" -out "$crt" -subj "/CN=$DOMEIN" \
      -addext "subjectAltName=DNS:$DOMEIN" >/dev/null 2>&1
    chmod 600 "$key"
  fi
  echo "$crt $key"
}

proxy_regels() {  # gedeelde regels voor alles wat naar de RecipAI-server gaat
  echo "        proxy_pass http://127.0.0.1:$API_POORT;"
  echo "        proxy_http_version 1.1;"
  echo "        proxy_set_header Connection \"\";"
  echo "        proxy_set_header Host \$host;"
  echo "        proxy_set_header X-Real-IP \$remote_addr;"
  echo "        proxy_set_header X-Forwarded-Proto \$scheme;"
}

# Let op: in dit bestand staat bewust nergens het woord voor de standaardsite van nginx.
# Het vangnet van de Duitse streken zoekt daarnaar en moet de baas blijven.
schrijf_site() {  # schrijf_site <cert> <key>   (leeg = alleen HTTP)
  local crt="$1" key="$2" cf_regels="" ip zone="${NAAM//-/_}"
  if [ "$CLOUDFLARE" = "ja" ]; then
    while IFS= read -r ip; do cf_regels+="    set_real_ip_from $ip;"$'\n'; done < <(cloudflare_ips)
    cf_regels+="    real_ip_header CF-Connecting-IP;"$'\n'
  fi
  {
    echo "# Gemaakt door de installer van RecipAI. Wordt overschreven bij bijwerken."
    echo "limit_req_zone \$binary_remote_addr zone=${zone}_api:10m rate=10r/s;"
    echo
    echo "server {"
    echo "    listen 80;"
    echo "    listen [::]:80;"
    echo "    server_name $DOMEIN;"
    echo
    echo "    location ^~ /.well-known/acme-challenge/ {"
    echo "        root $ACME_DIR;"
    echo "        default_type text/plain;"
    echo "    }"
    if [ -n "$crt" ]; then
      echo
      echo "    location / {"
      echo "        return 301 https://\$host\$request_uri;"
      echo "    }"
      echo "}"
      echo
      echo "server {"
      echo "    listen 443 ssl;"
      echo "    listen [::]:443 ssl;"
      if versie_minstens "$NGINX_VERSIE" "1.25.1"; then echo "    http2 on;"; fi
      echo "    server_name $DOMEIN;"
      echo
      echo "    ssl_certificate     $crt;"
      echo "    ssl_certificate_key $key;"
      echo "    ssl_protocols TLSv1.2 TLSv1.3;"
      echo "    ssl_session_cache shared:${zone}_ssl:5m;"
      echo "    add_header Strict-Transport-Security \"max-age=15552000\" always;"
    fi
    echo
    printf '%s' "$cf_regels"
    echo "    root $WEB_DIR;"
    echo "    index index.html;"
    echo "    charset utf-8;"
    echo "    server_tokens off;"
    echo "    client_max_body_size 1m;"
    echo
    echo "    gzip on;"
    echo "    gzip_types text/css application/javascript text/javascript application/json application/manifest+json image/svg+xml;"
    echo "    gzip_min_length 512;"
    echo
    echo "    add_header X-Content-Type-Options \"nosniff\" always;"
    echo "    add_header X-Frame-Options \"DENY\" always;"
    echo "    add_header Referrer-Policy \"strict-origin-when-cross-origin\" always;"
    echo "    add_header Permissions-Policy \"camera=(), microphone=(), geolocation=()\" always;"
    echo "    # Receptfoto's komen van de oorspronkelijke websites, daarom img-src https: http:"
    echo "    add_header Content-Security-Policy \"default-src 'self'; img-src 'self' data: https: http:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; manifest-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'\" always;"
    echo "    # Altijd even navragen of er een nieuwe versie is (goedkoop dankzij ETag)."
    echo "    add_header Cache-Control \"no-cache\" always;"
    echo
    echo "    # Een receptpagina die je eigen browser doorstuurt (bladwijzer of het deelmenu van de iPhone): mag groter zijn"
    echo "    location ~ ^/api/(ontvang|import-html)\$ {"
    echo "        limit_req zone=${zone}_api burst=10 nodelay;"
    echo "        client_max_body_size 9m;"
    proxy_regels
    echo "        proxy_read_timeout 120s;"
    echo "    }"
    echo
    echo "    # Foto's van een kookboek, PDF's en Word-bestanden (meerdere tegelijk)"
    echo "    location = /api/bestand {"
    echo "        limit_req zone=${zone}_api burst=10 nodelay;"
    echo "        client_max_body_size 40m;"
    echo "        client_body_timeout 120s;"
    proxy_regels
    echo "        proxy_read_timeout 120s;"
    echo "    }"
    echo
    echo "    location /api/ {"
    echo "        limit_req zone=${zone}_api burst=40 nodelay;"
    proxy_regels
    echo "        proxy_read_timeout 120s;"
    echo "    }"
    echo
    echo "    # Gedeelde recepten: een echte pagina (met voorvertoning in WhatsApp e.d.)"
    echo "    location /r/ {"
    echo "        limit_req zone=${zone}_api burst=40 nodelay;"
    proxy_regels
    echo "        proxy_read_timeout 20s;"
    echo "    }"
    echo
    echo "    location ~ /\\. {"
    echo "        deny all;"
    echo "    }"
    echo
    echo "    # Alle andere adressen (/recipe/..., /import?url=..., /create) zijn routes van de app zelf."
    echo "    location / {"
    echo "        try_files \$uri \$uri/ /index.html;"
    echo "    }"
    echo "}"
  } > "$NGINX_SITE"
  [ "$HEEFT_IPV6" = 1 ] || sed -i '/listen \[::\]/d' "$NGINX_SITE"
  ln -sf "$NGINX_SITE" "/etc/nginx/sites-enabled/$NAAM"
}

herlaad_nginx() {
  if ! nginx -t >/dev/null 2>&1; then
    nginx -t || true
    # Alleen ons eigen bestand weer uitzetten, zodat de andere sites op deze server gewoon blijven werken.
    rm -f "/etc/nginx/sites-enabled/$NAAM"
    if nginx -t >/dev/null 2>&1; then systemctl reload nginx >/dev/null 2>&1 || true; fi
    fout "De nginx-configuratie klopt niet (zie hierboven). Ik heb alleen mijn eigen site weer uitgezet; de rest draait gewoon door."
  fi
  systemctl enable nginx >/dev/null 2>&1 || true
  if systemctl is-active --quiet nginx; then systemctl reload nginx; else systemctl restart nginx; fi
}

LE_CRT="/etc/letsencrypt/live/$DOMEIN/fullchain.pem"
LE_KEY="/etc/letsencrypt/live/$DOMEIN/privkey.pem"
HTTPS=0

if [ "$CLOUDFLARE" = "ja" ]; then
  read -r CRT KEY < <(eigen_certificaat)
  schrijf_site "$CRT" "$KEY"
  herlaad_nginx
  HTTPS=1
  ok "HTTPS met een eigen certificaat (voor Cloudflare-modus Full)"
else
  if [ -s "$LE_CRT" ]; then
    schrijf_site "$LE_CRT" "$LE_KEY"
    herlaad_nginx
    HTTPS=1
    ok "Bestaand Let's Encrypt-certificaat gevonden"
  else
    schrijf_site "" ""
    herlaad_nginx
    ok "RecipAI draait nu via HTTP; certificaat aanvragen..."
  fi
fi
if ! grep -Rqs "default_server" /etc/nginx/sites-enabled/ /etc/nginx/conf.d/ 2>/dev/null; then
  info "Er is geen vangnet in nginx; via het kale IP-adres zie je Ubuntu's standaardpagina (niet erg)."
fi

# ------------------------------------------------------------------ firewall

stap "Firewall (UFW)"
SSH_POORTEN="$( (sshd -T 2>/dev/null | awk '/^port /{print $2}') || true)"
[ -n "$SSH_POORTEN" ] || SSH_POORTEN="$(grep -hE '^\s*Port\s+[0-9]+' /etc/ssh/sshd_config /etc/ssh/sshd_config.d/*.conf 2>/dev/null | awk '{print $2}' || true)"
[ -n "$SSH_POORTEN" ] || SSH_POORTEN="22"
for p in $SSH_POORTEN; do ufw allow "$p/tcp" comment "SSH" >/dev/null; done
ok "SSH blijft bereikbaar (poort $(echo "$SSH_POORTEN" | tr '\n' ' ' | sed 's/ *$//'))"

# Staat 80/443 al alleen open voor bepaalde adressen (bijvoorbeeld alleen Cloudflare)? Dan respecteren we dat.
UFW_STATUS="$(ufw status 2>/dev/null || true)"
BEPERKT=0
if printf '%s\n' "$UFW_STATUS" | grep -q "Status: active" \
   && printf '%s\n' "$UFW_STATUS" | grep -Eq '^(80|443)(/tcp)?[[:space:]]+ALLOW' \
   && ! printf '%s\n' "$UFW_STATUS" | grep -Eq '^(80|443)(/tcp)?[[:space:]]+ALLOW[[:space:]]+Anywhere'; then
  BEPERKT=1
fi
if [ "$BEPERKT" = 1 ] && [ "$CLOUDFLARE" = "ja" ]; then
  info "Poort 80/443 staat alleen open voor bepaalde adressen (zoals Cloudflare); dat laat ik zo."
elif [ "$BEPERKT" = 1 ]; then
  let_op "Poort 80/443 staat nu alleen open voor bepaalde adressen (bijvoorbeeld alleen Cloudflare)."
  let_op "Zonder Cloudflare moet RecipAI voor iedereen bereikbaar zijn. Dat geldt dan ook voor de andere sites."
  if ja_nee "Poort 80 en 443 voor iedereen openzetten?" "n"; then
    ufw allow 80/tcp comment "HTTP" >/dev/null
    ufw allow 443/tcp comment "HTTPS" >/dev/null
  else
    let_op "Niets veranderd. Zet $DOMEIN dan ook achter Cloudflare (oranje wolkje)."
  fi
else
  ufw allow 80/tcp comment "HTTP" >/dev/null
  ufw allow 443/tcp comment "HTTPS" >/dev/null
fi
if ! ufw status 2>/dev/null | grep -q "Status: active"; then
  ufw --force enable >/dev/null
fi
ok "Firewall actief (SSH, HTTP en HTTPS)"

# ------------------------------------------------------------------ Let's Encrypt

if [ "$CLOUDFLARE" = "nee" ] && [ "$HTTPS" = 0 ]; then
  stap "HTTPS-certificaat aanvragen bij Let's Encrypt"
  SERVER_IP="$(curl -fsS --max-time 8 -4 https://api.ipify.org 2>/dev/null || true)"
  DNS_IP="$(getent ahostsv4 "$DOMEIN" 2>/dev/null | awk 'NR==1{print $1}' || true)"
  if [ -n "$SERVER_IP" ] && [ -n "$DNS_IP" ] && [ "$SERVER_IP" != "$DNS_IP" ]; then
    let_op "$DOMEIN wijst naar $DNS_IP, maar deze server is $SERVER_IP."
  elif [ -z "$DNS_IP" ]; then
    let_op "$DOMEIN heeft (nog) geen A-record."
  fi
  CERTBOT_MAIL=(--register-unsafely-without-email)
  [ -n "$EMAIL" ] && CERTBOT_MAIL=(-m "$EMAIL")
  if certbot certonly --webroot -w "$ACME_DIR" -d "$DOMEIN" --non-interactive --agree-tos \
       "${CERTBOT_MAIL[@]}" --keep-until-expiring >/dev/null 2>&1; then
    mkdir -p /etc/letsencrypt/renewal-hooks/deploy
    cat > "/etc/letsencrypt/renewal-hooks/deploy/$NAAM-nginx.sh" <<'HOOK'
#!/bin/sh
systemctl reload nginx
HOOK
    chmod 755 "/etc/letsencrypt/renewal-hooks/deploy/$NAAM-nginx.sh"
    schrijf_site "$LE_CRT" "$LE_KEY"
    herlaad_nginx
    HTTPS=1
    ok "Certificaat geregeld; het wordt vanzelf verlengd"
  else
    let_op "Het certificaat aanvragen is niet gelukt. RecipAI draait voorlopig via http://$DOMEIN"
    let_op "Zorg dat $DOMEIN met een A-record naar deze server wijst en draai de installer daarna opnieuw."
  fi
fi

# ------------------------------------------------------------------ automatisch bijwerken

stap "Bijwerken vanaf GitHub"
cat > "/etc/systemd/system/$NAAM-update.service" <<SERVICE
[Unit]
Description=Nieuwste versie van RecipAI ophalen van GitHub
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=$UPDATE_BIN
SERVICE
cat > "/etc/systemd/system/$NAAM-update.timer" <<TIMER
[Unit]
Description=Elke 10 minuten kijken of er een nieuwe versie van RecipAI is

[Timer]
OnBootSec=4min
OnUnitActiveSec=10min
RandomizedDelaySec=45s
Persistent=true

[Install]
WantedBy=timers.target
TIMER
systemctl daemon-reload
if [ "$AUTOUPDATE" = "ja" ]; then
  systemctl enable --now "$NAAM-update.timer" >/dev/null 2>&1
  ok "Elke 10 minuten automatisch (logboek: journalctl -u $NAAM-update)"
else
  systemctl disable --now "$NAAM-update.timer" >/dev/null 2>&1 || true
  ok "Handmatig: sudo $NAAM-update"
fi

# ------------------------------------------------------------------ klaar

if [ "$HTTPS" = 1 ]; then URL="https://$DOMEIN"; else URL="http://$DOMEIN"; fi
echo
echo "${GROEN}${BOLD}Klaar!${RESET} RecipAI staat op ${BOLD}$URL${RESET}"
echo
if [ "$CLOUDFLARE" = "ja" ]; then
  echo "  In Cloudflare: A-record voor $DOMEIN naar deze server, proxy aan (oranje wolkje)"
  echo "  en bij SSL/TLS de modus ${BOLD}Full${RESET} (niet \"Full (strict)\")."
else
  echo "  DNS: een A-record voor $DOMEIN naar het IP-adres van deze server."
fi
echo "  Accounts en recepten: $DATA_DIR/recipai.db (back-ups in $BACKUP_DIR)."
echo "  Accounts bekijken:     sudo $NAAM gebruikers"
echo "  Wachtwoord vergeten:   sudo $NAAM wachtwoord iemand@voorbeeld.nl"
if [ "$VERTALER_OK" = 1 ]; then
  echo "  Vertaler:              sudo $NAAM vertaler   (taalmodellen in $DATA_DIR/modellen)"
fi
if [ "$BROWSER_OK" = 1 ]; then
  echo "  Lastige site testen:   sudo $NAAM lees https://...   (gaat zo nodig via de browserhulp)"
fi
if [ "$LEZEN_OK" = 1 ]; then
  echo "  Bestand testen:        sudo $NAAM bestand foto.jpg   (ook PDF en Word; --test controleert foto's lezen)"
else
  echo "  Bestand testen:        sudo $NAAM bestand recept.pdf   (PDF en Word; foto's lezen staat uit)"
fi
if [ "$TAALMODEL_OK" = 1 ]; then
  echo "  Taalmodel:             sudo $NAAM taalmodel   (proberen: sudo $NAAM vertaal --beste \"Pat the chicken dry.\")"
fi
echo "  Nu meteen bijwerken:   sudo $NAAM-update"
echo "  Instellingen wijzigen: draai de installer opnieuw (of pas $CONFIG aan)."
echo "  Verwijderen:           curl -fsSL https://raw.githubusercontent.com/Rudyh0/recipai/main/install.sh | sudo bash -s -- --verwijder"
