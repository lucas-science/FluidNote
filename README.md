# FluidNote

Petit panneau latéral pour KDE Plasma (X11). Il s'ouvre sur le bord droit de l'écran avec une animation en ressort, façon Dynamic Island, et contient :

- un mini lecteur musique qui pilote le lecteur en cours via MPRIS ;
- une to-do list, sauvegardée dans `~/.local/share/island-palette/todos.json`.

## Lancer

```bash
python3 palette.py
```

Le panneau s'ouvre et se ferme avec **Maj+Espace**. Pour changer le raccourci, définir la variable `PALETTE_SHORTCUT`, par exemple :

```bash
PALETTE_SHORTCUT="Meta+Space" python3 palette.py
```

## Dépendances

- Python 3
- PyQt5
- dbus-python
- KDE Plasma sous X11
