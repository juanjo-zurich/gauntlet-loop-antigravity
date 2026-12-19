# Gauntlet Loop para Google Antigravity

[🇬🇧 Read in English](README.md) | 🇪🇸 **Español**

Edición adaptada y endurecida de la skill **Gauntlet Loop** para Google Antigravity. Convierte cualquier objetivo en un prompt breve y listo para usar que fija un referente real verificable, coordina subagentes Constructor y Crítico independiente con contexto limpio, garantiza **comparaciones A/B realmente a ciegas**, limita las rondas automáticamente y cierra con una comprobación global de integración.

> **Créditos:** La técnica *Gauntlet Loop* es de [Matt Shumer](https://github.com/mshumer) ([Claude of Duty](https://github.com/mshumer/Claude-of-Duty)). El empaquetado original como skill para Claude Code es de Jay E en [RoboNuggets](https://robonuggets.com) ([`robonuggets/gauntlet-loop`](https://github.com/robonuggets/gauntlet-loop)). Licencia **CC BY 4.0**.

## Qué cambia respecto al original

| Aspecto | Original (`robonuggets/gauntlet-loop`) | Edición Antigravity (este repo) |
|---|---|---|
| Orquestación | `/loop` y `ultracode` de Claude Code | `invoke_subagent` / `run_workflow` nativos (combinable con `/goal`) |
| Comparación a ciegas | Solo instrucción en el prompt | [`scripts/blind_pair.py`](skills/gauntlet-loop/scripts/blind_pair.py) copia los bytes a `option_A` / `option_B` neutros con manifiesto sellado |
| Comprobación del referente | Se da por accesible | **Pre-flight fetch obligatorio**: se detiene si hay login, anti-bot o fallo de red |
| Freno de coste | Sin límite por defecto | **Tope de 5 rondas por pieza** por defecto + **detección de estancamiento** (2 rondas con el mismo fallo) |
| Calidad de conjunto | Solo pieza a pieza | **Puerta final de integración** (tipos, tests, build, accesibilidad y revisión visual completa) |
| Instalación | Copia manual de carpetas | Instalador [`install.sh`](install.sh) idempotente y sin dependencias (macOS Bash 3.2+ y Linux) |

## Instalación

### Instalación global (recomendada — disponible en todos tus proyectos)

```bash
curl -fsSL https://raw.githubusercontent.com/juanjo-zurich/gauntlet-loop-antigravity/main/install.sh | bash
```

Se instala en `~/.gemini/config/skills/gauntlet-loop` (configurable con `ANTIGRAVITY_SKILLS_DIR`).

### Instalación en un proyecto concreto

```bash
curl -fsSL https://raw.githubusercontent.com/juanjo-zurich/gauntlet-loop-antigravity/main/install.sh | bash -s -- --workspace .
```

Se instala en `<proyecto>/.agents/skills/gauntlet-loop`.

### Clonar e instalar en local

```bash
git clone https://github.com/juanjo-zurich/gauntlet-loop-antigravity.git
cd gauntlet-loop-antigravity
./install.sh
```

### Opciones del instalador

| Opción | Descripción |
|---|---|
| `--global` | Instala de forma global en `~/.gemini/config/skills/gauntlet-loop` (por defecto) |
| `--workspace <ruta>` | Instala en `<ruta>/.agents/skills/gauntlet-loop` |
| `--dest <ruta>` | Instala en `<ruta>/gauntlet-loop` |
| `--ref <git-ref>` | Rama o etiqueta para instalación remota desde GitHub (por defecto: `main`) |
| `--dry-run` | Simula las acciones sin modificar archivos |
| `--uninstall` | Desinstala `gauntlet-loop` de forma segura (no borra carpetas sin `SKILL.md`) |

## Cómo se usa

En cualquier chat de Antigravity:

```text
/gauntlet-loop rehacer la página de precios de mi SaaS; máximo 4 rondas por pieza
```

1. El agente te propone **2 o 3 referentes reales y comprobables** y espera tu elección.
2. Eliges uno (por ejemplo, `"La B"`).
3. Te devuelve un único prompt compacto (120–190 palabras) listo para una conversación nueva, o puedes responder `"lánzalo aquí"` para ejecutarlo en la misma sesión.
4. Para ejecuciones largas y continuas en una sesión nueva, puedes combinar el prompt con `/goal`.

Tienes tres ejemplos completos en [`skills/gauntlet-loop/references/examples.md`](skills/gauntlet-loop/references/examples.md).

## CLI `blind_pair.py`

Utilidad en Python 3.9+ sin dependencias externas que elimina nombres originales, marcas de tiempo y metadatos antes de que el crítico vea ninguna de las dos versiones:

```bash
# 1. Preparar option_A y option_B neutros (la salida no revela cuál es cuál)
python3 skills/gauntlet-loop/scripts/blind_pair.py stage \
  --bar ref/stripe-pricing.png \
  --candidate out/our-pricing.png \
  --out-dir .blind-staging \
  --label pricing-hero

# 2. Tras el veredicto binario (A o B) del crítico independiente, revelar el ganador
python3 skills/gauntlet-loop/scripts/blind_pair.py reveal \
  --manifest .blind-staging/sealed/<pair_id>.json \
  --winner B

# 3. Limpiar archivos temporales al terminar
python3 skills/gauntlet-loop/scripts/blind_pair.py clean \
  --out-dir .blind-staging
```

## Pruebas automatizadas

```bash
python3 -m unittest discover -s tests -v
bash -n install.sh && bash -n tests/test_installer.sh && bash tests/test_installer.sh
```

## Licencia y atribución

Distribuido bajo licencia [Creative Commons Attribution 4.0 International (CC BY 4.0)](LICENSE).

- **Técnica original:** [Matt Shumer](https://github.com/mshumer) — Gauntlet Loop / [`Claude-of-Duty`](https://github.com/mshumer/Claude-of-Duty).
- **Empaquetado original:** Jay E en [RoboNuggets](https://robonuggets.com) — [`robonuggets/gauntlet-loop`](https://github.com/robonuggets/gauntlet-loop).
- **Cambios en esta edición:** adaptación nativa a Google Antigravity (`invoke_subagent`, `run_workflow`, `/goal`), script `scripts/blind_pair.py` para pruebas ciegas reales, verificación previa del referente, tope de 5 rondas por defecto con detección de estancamiento, puerta final de integración, documentación bilingüe, pruebas automatizadas e instalador multiplataforma `install.sh`.
