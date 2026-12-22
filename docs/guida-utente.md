# Guida all'uso di DOCX.AI

DOCX.AI compila **qualsiasi modulo Word o Excel** (rapporti, verbali, richieste, schede,
checklist, offerte, moduli amministrativi…) partendo da informazioni scritte a parole
tue. L'intelligenza artificiale gira **sul tuo PC**: nessun dato viene inviato in
Internet. Ogni documento viene sempre **controllato e approvato da te** prima di
essere esportato.

![Home](img/home.png)

## 1. Primi passi

1. **Installa** l'app con `DOCX.AI-Setup.exe`: non servono diritti di amministratore.
   Sul Desktop compare il collegamento *DOCX.AI*.
2. Al primo avvio una breve procedura guidata chiede lingua e cartella dei dati.
3. **Installa il motore AI** (una volta sola, 0,7–2 GB): clicca su *AI non installata*
   in alto a destra, oppure lascia che lo faccia l'app se l'hai scelto nell'installer.
   Da quel momento l'AI funziona anche senza Internet.
4. Segui il **tour guidato** delle funzioni principali (lo rivedi da
   *Impostazioni → Aiuto e supporto*).

> Senza AI installata l'app funziona lo stesso: la bozza ha i campi vuoti da compilare
> a mano nella revisione.

> Aggiornamento da MaintenanceAI: i tuoi moduli, documenti e impostazioni vengono
> spostati automaticamente in DOCX.AI al primo avvio.

## 2. Moduli

Un **modulo** è il modello del documento: un tuo file Word (DOCX) o Excel (XLSX) in cui
i punti da compilare sono scritti come `{{nome_campo}}`, per esempio
`Cliente: {{cliente}}` oppure `Data della riunione: {{data_riunione}}`.

- **Nuovo modulo** (barra laterale o `Ctrl+N`): scegli *Da un mio file* e seleziona il
  DOCX/XLSX. Campi e mappatura vengono creati da soli. Indica il **tipo di documento**
  (es. "verbale di riunione", "richiesta d'acquisto"): l'AI lo usa per capire il contesto.
- **Editor visuale** (scheda *Modulo*): trascina i campi direttamente sulle pagine del
  documento, senza aprire Word. Il modulo è mostrato **esattamente com'è**
  (caratteri, tabelle, immagini, intestazioni, margini) se sul PC c'è Microsoft Word o
  LibreOffice (gratuito); senza, l'editor usa una vista semplificata. I moduli Excel
  mostrano il foglio con larghezze, colori, bordi e celle unite reali.
- **Elenco campi (avanzato)**: aggiungi, modifica o togli i campi da una tabella (doppio clic
  per modificare). **Celle Excel (avanzato)**: scegli in quale cella finisce ogni campo.

  ![Editor visuale](img/editor-template.png)

- **Documenti di riferimento**: listini, procedure, contratti, manuali (anche PDF e
  scansioni) nella cartella *Documenti di riferimento* del modulo. L'AI li usa come
  istruzioni e contesto, mai come prova dei fatti del documento corrente.
- **Regole AI del modulo**: istruzioni permanenti (es. "scrivi gli importi con due
  decimali"). L'AI le legge ma non può modificarle.

Esempi già pronti nella cartella `examples/modules`: *Verbale di riunione* (DOCX),
*Richiesta d'acquisto* (XLSX) e un rapporto di intervento tecnico.

## 3. Compilare un documento

![Compila](img/rapporto.png)

1. Seleziona il modulo nella barra laterale e apri la scheda **Compila**.
2. Scrivi le informazioni a parole tue, nell'ordine che preferisci: chi, cosa, quando,
   dove, importi, decisioni, esiti. Più dettagli dai, più campi vengono compilati. Puoi anche:
   - **aggiungere foto o immagini** (o aprire la *Fotocamera* di Windows): finiscono nel PDF;
   - passare a **Da documenti** per compilare leggendo altri file, tabelle o scansioni.

   Va bene anche scrivere di fretta: abbreviazioni comuni (*rapp*, *manut*, *matr*, *gg*, *xké*...)
   e correzioni a metà frase (*"costo 500 euro, anzi no 680"*, *"no scusa"*, *"no aspetta"*)
   vengono sistemate prima della compilazione: vale il valore detto dopo la correzione.
3. Premi **Compila con AI** (`Ctrl+E`). Le fasi (Contesto → AI → Verifica fonti →
   Revisione → Export) sono mostrate sotto il pulsante; con *Mostra l'output dell'AI in
   tempo reale* vedi il testo mentre viene generato.

### Opzioni

| Opzione | Effetto |
|---|---|
| Documenti di riferimento | Il materiale del modulo come istruzioni per l'AI |
| Storico del modulo | I documenti già approvati insegnano forma e terminologia (i dati non vengono copiati) |
| Controllo delle fonti | In revisione evidenzia i valori che non compaiono nelle informazioni fornite |
| Creatività dell'AI | Bassa = più fedele al testo (consigliato) |

## 4. Revisione e approvazione

![Revisione affiancata](img/revisione.png)

La revisione mostra **a sinistra le fonti** (il tuo testo e i documenti) e **a destra
i campi**. Cliccando un campo, viene evidenziata nelle fonti la frase da cui l'AI ha preso
il valore (passando il mouse sull'etichetta del campo la vedi scritta).

- **Trovato nelle fonti**: il valore compare nel testo o nei documenti.
- **Da verificare** (rosso): numeri, codici, date, importi o nomi che **non** compaiono
  nelle fonti, cioè probabili invenzioni dell'AI. Controllali sempre.
- **Dedotto**: valore scelto da un elenco o sì/no, non verificabile parola per parola.
- **Scritto da te**: valore corretto o aggiunto da te in revisione.
- **Mancante**: campo vuoto. Se è obbligatorio (*), l'app te lo ricorda prima di generare il
  documento.

Sui testi lunghi **Migliora testo** riscrive la frase in forma chiara e professionale
senza aggiungere fatti (puoi annullare); se il campo è vuoto lo scrive partendo dalle
informazioni fornite. Il risultato viene confrontato con l'originale: se l'AI ha aggiunto o
perso codici, numeri, date o nomi te lo segnala. La bozza viene **salvata automaticamente** ogni
20 secondi: se chiudi, la ritrovi in *Home → Bozze da completare*.

**Approva e genera il documento** produce nella cartella di esportazione:

- `*.pdf`: il documento impaginato, con le immagini;
- `*.docx` / `*.xlsx`: il tuo modello compilato;
- `*.json`: i dati approvati (fonte ufficiale).

Dalla finestra finale puoi aprire l'**anteprima PDF**, stampare o preparare un'**email**.

## 5. Storico

![Storico](img/storico.png)

- **Ricerca globale** (`Ctrl+F`) nel contenuto di tutti i documenti compilati.
- **Filtri** per stato, modulo, periodo (*gg/mm/aaaa*) e **per qualsiasi campo** del
  modulo (es. *Cliente = ACME*, *Urgenza = alta*).
- **Azioni** sui documenti selezionati (anche con il tasto destro): anteprima PDF,
  apri/modifica, **duplica**, **versioni**, cartella, elimina.
- **Esporta Excel**: riepilogo dei documenti filtrati, una riga per documento.
- **Importa da tabella**: ogni riga di un CSV/Excel diventa un documento, associando
  le colonne ai campi del modulo.

### Versioni

Ogni approvazione o modifica successiva salva una **versione**: la finestra *Versioni*
mostra cosa cambia rispetto alla versione attuale e permette di ripristinarla.

![Versioni](img/versioni.png)

## 6. Documenti AI

![Documenti AI](img/documenti-ai.png)

| Strumento | A cosa serve |
|---|---|
| Crea documento | Procedure, istruzioni, lettere o relazioni a partire dai documenti di riferimento |
| Modifica documento | Nuova versione di un DOCX/PDF/scansione secondo le tue richieste |
| Audit documenti | Date impossibili tra documenti collegati (ordine → intervento → collaudo, apertura → chiusura), documenti citati ma assenti, revisioni diverse da quella presente, tarature e offerte scadute, codici incoerenti, firme e responsabili mancanti |
| Compila da documenti | Compila un modulo leggendo altri documenti, tabelle e scansioni |
| Testo da scansione (OCR) | Estrae il testo da foto e PDF scansionati con l'OCR di Windows; **Lettura avanzata** per la scrittura a mano, anche in corsivo (modello facoltativo da *Componenti AI*, più lento) |
| Regole AI | Istruzioni permanenti generali o per modulo |

Gli originali non vengono mai modificati: ogni risultato è una nuova versione.

## 7. Impostazioni

![Impostazioni](img/impostazioni.png)

- **Aspetto**: tema chiaro, scuro o *come Windows*; lingua (italiano/inglese);
  **dimensione del testo** (80–160%, secondo lo spazio sullo schermo).

  ![Tema scuro](img/home-scuro.png)

- **Intelligenza artificiale**: profilo (*Leggero* per PC con poca RAM,
  *Equilibrato* consigliato, *Più veloce*), **accelerazione GPU** (schede con driver Vulkan),
  precaricamento, spegnimento dopo inattività, thread CPU, contesto, **ricerca semantica**
  nei documenti, controllo delle fonti.
- **Dati e backup**: cartella dati (anche **di rete**, con blocco contro l'uso
  contemporaneo da due PC), **backup** in un file ZIP, **ripristino**, backup automatico.
- **Aiuto e supporto**: questa guida, tour guidato, **pacchetto diagnostico** (log senza
  i tuoi documenti) e **segnalazione di un problema**.
- **Informazioni**: versione e **aggiornamenti automatici**. All'avvio DOCX.AI controlla
  se su GitHub c'è una nuova versione, la scarica in background e la installa quando
  chiudi l'app (oppure subito con *Riavvia e aggiorna*). Dati, moduli e modelli AI restano
  dove sono. Con lo ZIP portable l'app avvisa soltanto della nuova versione.

![Componenti AI](img/componenti-ai.png)

## 8. Scorciatoie da tastiera

| Tasti | Azione |
|---|---|
| `Ctrl+1` … `Ctrl+6` | Home, Compila, Storico, Modulo, Documenti AI, Impostazioni |
| `Ctrl+Tab` / `Ctrl+Shift+Tab` | Scheda successiva / precedente |
| `Ctrl+N` | Nuovo modulo |
| `Ctrl+E` | Compila con AI |
| `Ctrl+F` | Cerca nello storico |
| `Ctrl+B` | Mostra/nascondi la barra laterale |
| `Ctrl+,` | Impostazioni |
| `F1` | Guida |
| `F5` | Ricarica i moduli |
| `Esc` | Chiude la finestra di dialogo |
| `Canc` | Elimina i documenti selezionati (Storico) |

## 9. Domande frequenti

**Funziona con i miei moduli?** Sì, con qualsiasi DOCX o XLSX: basta indicare i punti da
compilare con `{{nome_campo}}` (o usare l'editor visuale). Con descrizioni dei campi e
tipo di documento l'AI è più precisa.

**L'AI inventa dei dati?** Le regole interne le vietano di inventare date, nomi, codici,
importi e numeri. In più, dopo ogni compilazione un **controllo automatico** (che non usa
l'AI) confronta date, numeri, codici e nomi con quanto hai scritto: una data o un numero
che non compare nel tuo testo viene tolto (o corretto, se giorno e mese erano scambiati) e
il campo resta da compilare in revisione. Per ogni campo l'AI deve anche citare la frase del
tuo testo da cui ha preso il valore: Sì/No e scelte da elenco senza una frase che li confermi
vengono tolti, così come le caselle Sì e No spuntate insieme. Le date scritte in qualsiasi
forma ("lunedì scorso", "il 15", "dal 3 al 5 ottobre", "entro il 30/11") sono calcolate dal
programma e assegnate al campo giusto guardando le parole vicine ("prossimo incontro il 15").
Il *controllo delle fonti* evidenzia in rosso
gli altri valori che non compaiono nelle fonti. I modelli più piccoli sbagliano più spesso: con almeno 8 GB di RAM
(o una scheda video dedicata) installa il **Qwen3 4B Instruct** (Impostazioni → Componenti AI), con almeno 6 GB l'1.7B. L'app usa
automaticamente il modello più preciso installato che entra nella memoria libera.

**Serve Internet?** Solo per scaricare una volta i componenti AI.

**Il PDF esportato è uguale al modulo?** Sì, se c'è Microsoft Word o LibreOffice: il PDF è
il modulo compilato impaginato da Word (note di revisione e foto in coda). Senza, l'app
crea un PDF riassuntivo con i dati.

**L'AI è lenta.** Usa il profilo *Leggero*, attiva la GPU se disponibile, chiudi i
programmi che occupano RAM.

**Dove sono i miei dati?** In `%LOCALAPPDATA%\DOCX.AI` (o nella cartella scelta in
*Impostazioni → Dati*). Fai un **backup** periodico; quello automatico è settimanale.

**Posso usare l'app da più PC?** Sì, con una cartella dati di rete, ma non dallo stesso
archivio contemporaneamente: l'app avvisa se succede.

**Windows mostra "PC protetto da Windows".** L'installer non è firmato digitalmente:
clicca *Ulteriori informazioni → Esegui comunque*.

**Qualcosa non funziona.** *Impostazioni → Aiuto e supporto → Segnala un problema*.
