# hw-agent-skills

Agent Skills for hardware engineers: PCB design review, PCB layout and release checks,
written from boards that were actually built. Each folder under `skills/` follows the open
[Agent Skills](https://agentskills.io/specification) format (`SKILL.md` with YAML
frontmatter, optional `scripts/` and `references/`), so the same files work in any agent
that supports it.

Bản tiếng Việt: [xem bên dưới](#tiếng-việt).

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

## Tiếng Việt

Bộ Agent Skill cho kỹ sư phần cứng: soát thiết kế, layout và kiểm gói sản xuất PCB, viết ra
từ những board đã làm thật. Mỗi thư mục trong `skills/` theo định dạng mở
[Agent Skills](https://agentskills.io/specification) (`SKILL.md` có YAML frontmatter, kèm
`scripts/` và `references/` nếu cần), nên dùng được với mọi agent hỗ trợ định dạng này.

| Skill | Dùng khi | Cần có |
|---|---|---|
| [kicad-design-review](skills/kicad-design-review/SKILL.md) | Soát schematic và PCB KiCad trước khi đặt board. Một script gom DRC, ERC, đối chiếu schematic với PCB, netlist, thống kê board, đối chiếu BOM và ảnh render. Sau đó skill dẫn soát mạch theo từng khối, có luật kèm nguồn cho cổng RS-485 và cho bảo vệ ESD, xung sét, cắm nhầm dây ở I/O hiện trường và đầu vào nguồn. | KiCad có `kicad-cli` (đã kiểm trên 10.0.1) |
| [kicad-pcb-layout](skills/kicad-pcb-layout/SKILL.md) | Để agent đặt linh kiện và đi dây board KiCad, người duyệt ở ba cổng. Có bộ luật layout kèm lý do của từng luật, script soát hình học, so netlist từng chân trước và sau khi sửa, và script đánh lại designator. | KiCad và Python đi kèm KiCad |
| [ddr-layout-review](skills/ddr-layout-review/SKILL.md) | Soát bus DRAM (DDR3/DDR4/LPDDR3/LPDDR4) trên board SoC hoặc FPGA. Script lần đồng từ pad bộ điều khiển tới từng pad DRAM, báo lệch độ dài trong byte lane, lệch trong cặp strobe và cặp clock, address so với clock tại từng chip, lớp và via đã đi qua, so với profile điền từ hướng dẫn của hãng. Luật có ghi nguồn và lý do. | KiCad và Python đi kèm KiCad (đã kiểm trên 10.0.1) |
| [pcb-release-review](skills/pcb-release-review/SKILL.md) | Kiểm gói sản xuất xuất từ Altium (Gerber, drill, BOM, pick and place, schematic PDF) trước khi gửi nhà gia công và lắp ráp. | Python 3, UnRAR cho gói `.rar` |

Những việc các skill này **không** làm:

- Không đo board thật. Mọi kết luận lấy từ file thiết kế và tính toán, và skill soát buộc
  báo cáo ghi rõ điều đó.
- Không tự chọn thông số đặt hàng (độ dày, bề mặt, màu). Skill hỏi lại.
- Không sửa dự án gốc. Script soát chạy trên bản chép.

Cài đặt: chép hoặc liên kết thư mục skill vào thư mục skill của agent, ví dụ
`~/.claude/skills/`. Muốn phần soát có cả kiểm hình học layout thì đặt `kicad-design-review`
và `kicad-pcb-layout` cạnh nhau.

Tình trạng: đã kiểm trên KiCad 10.0.1, Windows. `kicad_review.py` đã chạy trọn trên một
board phần cứng mở công khai. Nền tảng khác và KiCad bản cũ hơn chưa thử.

## License

MIT. See [LICENSE](LICENSE).
