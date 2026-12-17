# Hlídač error fares → notifikace na Android

Každých 15 minut projde weby s akčními letenkami (Pelipecky CZ/SK, Cestujlevne, Zaletsi, Fly4free COM/PL, Premium-flights, Travel-Dealz, Urlaubspiraten). Když najde něco zajímavého, pošle ti push notifikaci na telefon. Běží zdarma na GitHubu, takže počítač nemusí být zapnutý.

| Notifikace | Kdy | Priorita |
|---|---|---|
| 🚨 ERROR FARE – Japonsko | error fare / chybná cena + Japonsko (odkudkoliv) | max (prorazí i tichý režim, pokud to povolíš) |
| 🔥 Business do Japonska | business + Japonsko + odlet z okolí | max |
| ⚠️ Error fare z okolí | error fare z PRG/VIE/MUC/WAW/BUD/BER… kamkoliv | vysoká |
| ✈️ Akce do Japonska | jakákoliv akce do Japonska z okolí | normální |

Kliknutím na notifikaci otevřeš článek. Typy notifikací zapneš nebo vypneš v `hlidac.py` → `ALERTS`, klíčová slova a weby jsou tamtéž.

---

## Nastavení (cca 10 minut)

### 1) Telefon: aplikace ntfy
1. Z Google Play nainstaluj **ntfy** (od Philipp Heckel, zdarma, bez registrace).
2. Klepni na **+** (Subscribe to topic) a zadej svůj tajný kanál:
   ```
   letenky-uebip8a4g52vq1
   ```
   Kdo zná název, může číst tvoje notifikace. Nikde ho nesdílej.
3. Doporučeno: Nastavení Androidu → Aplikace → ntfy → Baterie → **Neomezeno**, aby notifikace chodily okamžitě.
4. Volitelně: v ntfy u kanálu zapni, ať notifikace s prioritou max prorazí režim Nerušit.

### 2) GitHub: spouštění každých 15 minut
1. Založ si účet na https://github.com (pokud nemáš).
2. **New repository**: název např. `hlidac-letenek`, zvol **Public** (akce jsou tak zdarma bez limitu minut), zaškrtni *Add a README*.
3. V repu klikni **Add file → Upload files** a přetáhni:
   - `hlidac.py`
   - složku `.github` (obsahuje `workflows/hlidac.yml`)

   > Pokud se složka `.github` přetažením nenahraje, dej **Add file → Create new file**, do názvu napiš `.github/workflows/hlidac.yml` a vlož obsah souboru.
4. **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `NTFY_TOPIC`
   - Secret: `letenky-uebip8a4g52vq1`
5. **Actions** → vlevo *Hlidac letenek* → **Run workflow**.
   Do minuty ti na telefon přijde „✅ Hlídač letenek spuštěn“. Od té doby běží sám.

### Údržba
- U veřejných rep GitHub plánované běhy vypne po **60 dnech bez aktivity v repu** (předem pošle e-mail). Stačí pak v záložce Actions kliknout *Enable workflow* nebo do repa cokoli commitnout.
- GitHub cron se může zpozdit o 5–15 minut. Na error fares to obvykle stačí.

---

## Lokální test na PC (volitelné)
```powershell
cd "d:\DOKUMENTY\JP travel\hlidac-letenek"
$env:NTFY_TOPIC = "letenky-uebip8a4g52vq1"
python hlidac.py --test      # testovací notifikace na telefon
python hlidac.py --all       # vypíše, co by teď ve feedech zachytil (nic neposílá)
```

## Co neumí
- **Secret Flying** blokuje automatické čtení (HTTP 403). Nainstaluj si jejich aplikaci nebo odebírej jejich Telegram.
- Nehlídá přímo ceny v rezervačních systémech, jen weby, které akce hlásí. Na to použij Google Flights hlídání cen (aplikace Google na Androidu taky posílá upozornění).
