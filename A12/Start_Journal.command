#!/bin/zsh -f
cd "${0:A:h}" || exit 1
if [[ ":$PATH:" == *:/usr/bin:* ]]; then
  export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
fi
for py in ${(u)path}; do
  [[ -x "$py/python3" ]] || continue
  if [[ "$py" == /usr/bin ]] && ! /usr/bin/xcode-select -p >/dev/null 2>&1; then
    continue
  fi
  if "$py/python3" -B -c 'import sys; sys.exit(sys.version_info < (3,10))' 2>/dev/null; then
    exec "$py/python3" -X utf8 -B App/launch_journal.py
  fi
done
print -u2 'Для запуска нужен Python 3.10 или новее. Без Python откройте в браузере автономную панель с сохранёнными результатами:'
print -u2 -- "$PWD/App/dashboard.html"
exit 1
