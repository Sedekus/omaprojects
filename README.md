# omaprojects 1.2.1

[Русский](#русский) · [English](#english) · [App](dist/omaprojects.owl) · [Widget](dist/omaprojects-widget.owl)

## Русский

**Менеджер проектов для Omalauncher с Git и выбором агента для каждого проекта.**

Создайте локальный проект или клонируйте репозиторий по HTTPS либо SSH. Откройте файлы, проверьте изменения и продолжите диалог с агентом в нужной папке. С домашнего экрана видны избранные проекты и состояние Git.

- Ищите проекты по названию и описанию. Закрепляйте их или убирайте в архив без удаления файлов.
- Выбирайте файлы для коммита, просматривайте историю и переключайте ветки. Fetch обновляет сведения о сервере. Pull допускает только fast-forward. Push требует подтверждения.
- Запускайте отдельные задачи разработки, тестирования и документации. Настраивайте шаблон AGENTS.md. Стандартные инструкции написаны на английском. При клонировании существующий AGENTS.md сохраняется.
- Интерфейс поддерживает русский и английский и использует системную тему Omarchy.

### Установка

1. Нужен Omalauncher с OWL 34 или новее и установленным Arch Linux. Скачайте [приложение](dist/omaprojects.owl) и [виджет](dist/omaprojects-widget.owl) из репозитория или распакуйте архив.
2. Скопируйте `omaprojects.owl` в `~/.config/omalauncher/widgets/`. Для виджета добавьте туда `omaprojects-widget.owl`. Можно установить любой файл отдельно. Если у вас есть собственные изменения в одноимённых файлах, сохраните их перед заменой.
3. Откройте «omaprojects» в меню приложений. Если лаунчер предлагает установить недостающие пакеты, нажмите «Установить». Встроенные скрипты распакуются при первом запуске без загрузки дополнительного кода.
4. Для диалогов установите и авторизуйте агента через настройки Omalauncher. По умолчанию используется системный агент. Git и список проектов доступны и без агента.

### Данные и ограничения

Приложение проверяет список проектов и состояние Git раз в минуту, виджет — раз в пять минут.

На этом устройстве приложение показывает папки в `~/Projects`, содержащие AGENTS.md или Git. Оно использует локальные настройки, SSH и историю установленного агента. В поставке нет пользовательских проектов, ключей, аккаунтов или переписки. Скриншоты содержат вымышленные примеры. Использование удалённых Git-серверов и агентов регулируется настройками этих сервисов. Не вставляйте пароли и токены в URL. Используйте доверенные репозитории и проверяйте адрес перед Push.

Коммит включает всё текущее содержимое выбранных файлов. Git-статус отражает последние полученные данные. Для фонового SSH настройте ключ и заранее проверьте отпечаток хоста.

### Выбор агента

Нажмите имя агента в настройках приложения или на вкладке «Агент» в карточке проекта. Список поступает из Omalauncher. Выбор проекта имеет приоритет над настройкой приложения, затем используется системный агент. «Как в приложении» и «Системный» сбрасывают соответствующий выбор. Виджет использует те же настройки. При удалении выбранного агента нужно выбрать замену.

Новые диалоги получают английское задание прочитать AGENTS.md или README. Встроенная история доступна для Codex. Pi, Claude Code, Qwen Code и Oh My Pi используют собственный выбор сессий. Для Kimi есть продолжение. При первом быстром запуске этих агентов создаётся диалог с инструкциями. Для существующей сессии нажмите «Продолжить». Другие агенты запускаются с новым заданием. Возможности зависят от версии CLI.

Программный код приложения и виджета распространяется по [лицензии MIT](dist/LICENSE). При передаче копии сохраните текст лицензии и уведомление об авторских правах.

---

## English

**A project manager for Omalauncher with Git and a separate choice of agent for each project.**

Create a folder or clone a repository over HTTPS or SSH. Browse files, review changes and resume a conversation in the right working directory. The optional home screen widget lets you launch an agent or open files in one tap.

- Search names and descriptions, pin favorites and archive projects without moving files.
- Select files for commits, review history and manage branches. Fetch refreshes remote information. Pull is fast-forward only. Push requires confirmation.
- Start development, testing or documentation tasks. Customize the English AGENTS.md template. Cloning preserves existing instructions.
- The interface follows the system language (English or Russian) and Omarchy theme.

### Installation

1. Use Omalauncher with OWL 34 or later and Arch Linux installed. Download the [app](dist/omaprojects.owl) and [widget](dist/omaprojects-widget.owl) from the repository or extract the archive.
2. Copy `omaprojects.owl` and optionally `omaprojects-widget.owl` into `~/.config/omalauncher/widgets/`. Either file can run independently. Back up any local modifications before replacing files with the same names.
3. Open “omaprojects” in the app drawer. Choose Install if prompted for missing packages. The included Python modules are installed locally on first use.
4. Install and sign in to your preferred agent through Omalauncher. omaprojects follows the launcher default initially. Other features work without an agent.

### Data and limitations

The app checks the project list and Git status every minute. The widget checks every five minutes.

omaprojects lists local folders in `~/Projects` containing AGENTS.md or Git metadata. It uses this device’s preferences, SSH configuration and agent history. No personal projects, keys, accounts or chat history are bundled. Screenshots use fictional data. Remote Git operations and agent requests use the services you configure. Keep credentials out of repository URLs, use trusted projects and check the destination before pushing.

Commits include the entire current contents of selected files. Git status uses the last fetched data. Configure noninteractive SSH access and verify the host fingerprint before connecting.
### Choosing an agent

Tap the agent name in Settings or in the Agent tab of a project. Omalauncher supplies the list. A project override takes priority over the app preference, then the system default. Choose “Use app default” or “System default” to reset that level. The widget follows the same selection. If your chosen agent is removed, select a replacement.

New chats receive English instructions to read AGENTS.md or the README. Codex has in-app history. Pi, Claude Code, Qwen Code and Oh My Pi use native session pickers. Kimi supports continuation. For these native agents the first quick launch starts a conversation with instructions. Select Continue to access a previous session directly. Other agents start a new task. Support depends on the CLI version.

The app and widget code are distributed under the [MIT License](dist/LICENSE). Keep the copyright and license notices with copies.

## Скриншоты · Screenshots

![omaprojects](dist/screenshots/01-projects.png)
![Git](dist/screenshots/02-git.png)
![Агент · Agent](dist/screenshots/03-agent.png)
![Клонирование · Clone](dist/screenshots/04-clone.png)
![Виджет · Widget](dist/screenshots/05-widget.png)

![Выбор агента · Agent picker](dist/screenshots/06-agent-picker.png)

<!-- development -->
## Development

Edit the templates in `ui/` and the Python modules at the repository root. Each OWL file embeds its own runtime. Rebuild both before running the release tests.

```sh
python build_release.py
python -B -m unittest discover
python package_release.py
```

On an Omalauncher device, use `python build_release.py --install` to install both files and then check the rendered previews.

```sh
cd ~/.config/omalauncher/widgets
owl-check omaprojects.owl omaprojects-widget.owl
```

Use fictional projects for screenshots. Keep credentials, session data, local settings and archives out of Git.
