# VANDAL CONNECT — katalog ekosystemu aplikacji

## Zasada

Nie da się bezpiecznie podłączyć automatycznie każdej aplikacji istniejącej na GitHubie. Repozytorium może zawierać projekt bez publicznego API, bez OAuth, bez utrzymania lub bez prawa do dostępu do danych klienta. VANDAL ma obsługiwać **każdą aplikację, która udostępnia bezpieczny, legalny interfejs integracji**, przez niezależny adapter i jawny manifest możliwości.

Nie instalujemy ani nie uruchamiamy losowego kodu z GitHuba w głównym procesie aplikacji. Każdy adapter jest osobnym, ograniczonym komponentem. Open-source nie oznacza automatycznie bezpieczne.

## Priorytetowy katalog

| Obszar | Dostawcy / aplikacje | Preferowany interfejs | Pierwsze możliwości |
|---|---|---|---|
| Poczta, kalendarz, pliki | Google Workspace | OAuth 2.0, Google APIs | Gmail read, Drive search/read, Calendar read |
| Poczta, pliki, spotkania | Microsoft 365 / Graph | OAuth 2.0 delegated | Outlook read, OneDrive/SharePoint read, Calendar read |
| Komunikacja | Slack, Microsoft Teams | OAuth/API | wyszukiwanie i odczyt wybranych kanałów/wiadomości |
| Dokumenty i wiki | Notion, Confluence | OAuth/API token | wyszukiwanie i odczyt stron |
| Pliki | Dropbox, Box, Nextcloud, ownCloud | OAuth/WebDAV/API | lista, wyszukiwanie, pobieranie metadanych i treści |
| Zadania i projekty | Asana, Trello, Jira, Linear, ClickUp, monday.com | OAuth/API | odczyt projektów, zadań i statusów |
| CRM | HubSpot, Salesforce | OAuth/API | odczyt kontaktów, firm, szans i aktywności |
| Formularze i tabele | Airtable, Google Sheets, Microsoft Excel | OAuth/API | odczyt tabel, rekordów i arkuszy |
| Spotkania | Zoom, Google Meet, Teams | OAuth/API | metadane spotkań i dostępne transkrypcje |
| Podpis i dokumenty | DocuSign, Adobe Acrobat Sign | OAuth/API | status dokumentu i odczyt po zgodzie |
| Finanse | sevDesk, lexoffice, DATEV, Xero, QuickBooks | OAuth/API/partner API | odczyt faktur i statusów; bez płatności |
| ERP / back-office | Odoo, ERPNext, SAP | OAuth/API/webhooks | odczyt danych zgodnie z rolą i konfiguracją klienta |
| Dokumenty open-source | ONLYOFFICE, Collabora Online, Paperless-ngx | REST/WebDAV/partner API | odczyt i zarządzanie plikami według możliwości konkretnego serwera |
| Tożsamość | Google, Microsoft Entra, Apple, Auth0 | OIDC/OAuth | logowanie do VANDAL; oddzielne od dostępu do danych aplikacji |

Lista jest mapą kandydatów do walidacji, nie deklaracją istniejących integracji. Dostępność API, zakresy, limity i wymagania weryfikacyjne trzeba sprawdzić dla konkretnego planu i typu konta.

## Apple — ważne rozróżnienie

Sign in with Apple służy do logowania użytkownika do VANDAL. Nie daje ogólnego dostępu do Apple Mail, iCloud Drive, kalendarza ani danych iPhone'a. Każda taka funkcja wymaga osobnego, wspieranego interfejsu Apple albo świadomie zaprojektowanego przepływu eksportu/importu. Nie będziemy obiecywać integracji iCloud na podstawie samego Apple ID.

## Izolacja konektorów

Każdy provider otrzymuje:
- własny adapter i wersjonowany manifest capabilities;
- osobną konfigurację, listę dozwolonych hostów i endpointów;
- tokeny przechowywane wyłącznie w szyfrowanym magazynie sekretów, rozdzielone od tabel biznesowych;
- dostęp do tokenu tylko na czas konkretnego wywołania przez Tool Broker;
- minimalne scope'y i kontrolę ich faktycznego przyznania;
- limity czasu, rozmiaru odpowiedzi, liczby żądań i retry;
- walidację schematów odpowiedzi i sanitizację danych;
- audyt bez sekretów;
- testy kontraktowe, testy izolacji tenantów i testy prompt injection;
- możliwość odłączenia, rotacji/odwołania zgody i wyłączenia adaptera bez wpływu na inne integracje.

Adapter nie ma bezpośredniego dostępu do całej bazy VANDAL ani do tokenów innych dostawców. Preferowany model wykonania: osobny proces/worker lub izolowana usługa z egress allowlist; nie uruchamiamy niezweryfikowanych pluginów w procesie API.

## Standard manifestu konektora

Każdy adapter deklaruje: provider_id, wersję, właściciela, oficjalne domeny API, sposób uwierzytelniania, wymagane i opcjonalne scope'y, capabilities read/write, schematy wejścia/wyjścia, limity, region przetwarzania, wymagane zgody i link do dokumentacji.

Capability jest domyślnie wyłączona. Włączenie następuje dopiero po przeglądzie bezpieczeństwa, testach i konfiguracji dostawcy.

## Kolejność realizacji

1. Dokończyć bezpieczny rejestr i OAuth Google/Microsoft.
2. Dodać odświeżanie tokenów, sprawdzanie ważności połączenia i read-only adaptery Google Workspace.
3. Dodać Microsoft Graph read-only.
4. Zbudować panel „Połącz aplikację” z filtrem, statusem, zakresem dostępu, ostatnim sprawdzeniem i rozłączaniem.
5. Wdrożyć wspólny Tool Broker i podłączyć VANDAL DNA.
6. Następnie Slack, Notion/Confluence, Dropbox/Box/Nextcloud i narzędzia zadań.
7. CRM, finanse i ERP dopiero po testach uprawnień, audytu i wymagań prawnych.
8. Zapis/zewnętrzne działania uruchamiać osobno, po podglądzie i potwierdzeniu.

## Kryteria przyjęcia konektora

- oficjalne API i legalny model dostępu;
- OAuth/klucz z minimalnymi uprawnieniami;
- szyfrowanie sekretów i brak ich w logach;
- izolacja tenantów oraz użytkowników;
- testy błędów, wygaśnięcia tokenu, odwołania zgody, rate limit i ponowień;
- testy prompt injection i danych niezaufanych;
- read-only jako domyślny tryb;
- potwierdzenie przed zapisem;
- dokumentacja ograniczeń i rzeczywistych możliwości.

## Status na dzień utworzenia

Google Workspace i Microsoft 365 mają w PR bazę OAuth i szyfrowane przechowywanie tokenów. Nie oznacza to jeszcze gotowych adapterów do odczytu Gmaila, Drive, Calendar ani Microsoft Graph. Pozostałe pozycje są kandydatami w katalogu, a nie wdrożonymi integracjami.
