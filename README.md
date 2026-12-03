# hw-agent-skills

Agent Skills for hardware engineers: PCB design review, PCB layout and release checks,
written from boards that were actually built. Each folder under `skills/` follows the open
[Agent Skills](https://agentskills.io/specification) format (`SKILL.md` with YAML
frontmatter, optional `scripts/` and `references/`), so the same files work in any agent
that supports it.

## Skills

| Skill | Use it for | Needs |
|---|---|---|
| [kicad-design-review](skills/kicad-design-review/SKILL.md) | Reviewing a KiCad schematic + PCB before ordering. One script collects DRC, ERC, parity, netlist, board statistics, BOM cross-check and renders. The skill then guides a block-by-block electrical review, with sourced rules for RS-485 ports and for ESD, surge and miswiring protection of field I/O and power inputs. | KiCad with `kicad-cli` (validated on 10.0.1) |
| [kicad-pcb-layout](skills/kicad-pcb-layout/SKILL.md) | Letting an agent place and route a KiCad board while a human approves at three gates. Includes layout rules with the reason behind each one, a geometry audit script, a pin-by-pin netlist diff and a designator renumbering script. | KiCad with its bundled Python |
| [ddr-layout-review](skills/ddr-layout-review/SKILL.md) | Reviewing the DRAM bus (DDR3/DDR4/LPDDR3/LPDDR4) of a SoC or FPGA board. A script walks the copper from the controller pad to each DRAM pad and reports byte-lane skew, strobe and clock pair skew, address vs clock at each chip, layers and vias, checked against a profile filled from the vendor guide. Rules come with their source and reason. | KiCad with its bundled Python (validated on 10.0.1) |
| [pcb-release-review](skills/pcb-release-review/SKILL.md) | Checking an Altium manufacturing release (Gerber, drill, BOM, pick and place, schematic PDF) before it is sent to an assembly house. | Python 3, UnRAR for `.rar` packages |

## What these skills will not do

- They do not measure a real board. Every conclusion comes from design files and
  calculation, and the review skills require the report to say so.
- They do not decide fabrication parameters (thickness, finish, colour). They ask.
- They do not modify the source project. Review scripts work on a copy.

## Install

Copy or link a skill folder into your agent's skills directory, for example
`~/.claude/skills/`. Keep `kicad-design-review` and `kicad-pcb-layout` side by side if you
want the review to include the layout geometry audit.

## Status

Validated on KiCad 10.0.1 on Windows. `kicad_review.py` was run end to end on one public
open-hardware board. Other platforms and older KiCad versions are untested.

## License

MIT. See [LICENSE](LICENSE).
