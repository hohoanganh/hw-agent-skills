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
| [kicad-pcb-layout](skills/kicad-pcb-layout/SKILL.md) | Letting an agent place and route a KiCad board while a human approves at three gates. Includes layout rules with the reason behind each one, a geometry audit script, a script that sets and proves the JLCPCB fab floor in Board Setup and `.kicad_dru`, audits for power zones and zone islands, a pin-by-pin netlist diff, a designator renumbering script and a script that exports the board's footprints and 3D models into one library of its own. | KiCad with its bundled Python |
| [kicad-schematic](skills/kicad-schematic/SKILL.md) | Drawing and tidying KiCad schematics in a hand-drawn style: wires inside each block, local labels inside a sheet, global labels only between sheets and gathered in one port frame, power symbols for rails, 50 mil grid, A3 sheets, English text. An audit script reports T-joints without a junction, dangling wire ends, parts joined only by labels, single-pin nets and off-grid points; two fix scripts (global to local labels, grid snap) run on a copy, a netlist comparison by pin groups proves nothing changed, and a script moves a schematic onto one symbol library of its own. | Python 3; `kicad-cli` for netlists (validated on 10.0.1) |
| [ddr-layout-review](skills/ddr-layout-review/SKILL.md) | Reviewing the DRAM bus (DDR3/DDR4/LPDDR3/LPDDR4) of a SoC or FPGA board. A script walks the copper from the controller pad to each DRAM pad and reports byte-lane skew, strobe and clock pair skew, address vs clock at each chip, layers and vias, checked against a profile filled from the vendor guide. Rules come with their source and reason. | KiCad with its bundled Python (validated on 10.0.1) |
| [kicad-jlc-fab](skills/kicad-jlc-fab/SKILL.md) | Exporting a JLCPCB order package from KiCad in one command (zipped Gerber + drill, BOM and CPL with the JLC columns), then cross-checking BOM against CPL, missing LCSC numbers, bottom-side and hand-soldered parts, polarity marks against the schematic and surcharged vias, and walking the user through each tab of the JLCPCB order page. | KiCad with `kicad-cli` and its bundled Python |
| [kicad-lcsc-library](skills/kicad-lcsc-library/SKILL.md) | Pulling symbol, footprint and 3D model for LCSC part numbers into a project library with easyeda2kicad, registering it in the project tables, and checking pin count against pad count, pitch and pad size against the footprint name, courtyard and 3D paths. | Python 3 with `easyeda2kicad`, KiCad |
| [kicad-thermal-sim](skills/kicad-thermal-sim/SKILL.md) | Steady-state 3D thermal simulation of a KiCad board with KiTherm, run from the command line: a power table with the source of every number becomes a project file, the board is meshed and solved, and the skill reports part temperatures, rises and thermal resistances as simulated, not measured. Includes the mesh settings and traps found on a real 2-layer board. | KiTherm v0.2.0 (GPL-3.0) in its own Python environment, KiCad 10 |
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
| [kicad-pcb-layout](skills/kicad-pcb-layout/SKILL.md) | Để agent đặt linh kiện và đi dây board KiCad, người duyệt ở ba cổng. Có bộ luật layout kèm lý do của từng luật, script soát hình học, script đặt và chứng minh sàn sản xuất JLCPCB trong Board Setup và `.kicad_dru`, script soát vùng đồng nguồn và đảo đồng, so netlist từng chân trước và sau khi sửa, script đánh lại designator, và script xuất footprint và model 3D của board ra thư viện riêng của dự án. | KiCad và Python đi kèm KiCad |
| [kicad-schematic](skills/kicad-schematic/SKILL.md) | Vẽ và dọn schematic KiCad theo kiểu vẽ tay: trong khối nối bằng dây, nhãn thường trong sheet, nhãn global chỉ cho net sang sheet khác và gom vào một khung cổng, rail dùng ký hiệu nguồn, lưới 50 mil, khổ A3, chữ tiếng Anh. Script soát báo chữ T thiếu junction, đầu dây hở, linh kiện chỉ nối bằng nhãn, net một chân, điểm lệch lưới; hai script sửa (global sang nhãn thường, căn lưới) chạy trên bản sao, so netlist theo nhóm chân để chứng minh không đổi mạch, và script chuyển schematic sang một thư viện symbol riêng của dự án. | Python 3; `kicad-cli` để xuất netlist (đã kiểm trên 10.0.1) |
| [ddr-layout-review](skills/ddr-layout-review/SKILL.md) | Soát bus DRAM (DDR3/DDR4/LPDDR3/LPDDR4) trên board SoC hoặc FPGA. Script lần đồng từ pad bộ điều khiển tới từng pad DRAM, báo lệch độ dài trong byte lane, lệch trong cặp strobe và cặp clock, address so với clock tại từng chip, lớp và via đã đi qua, so với profile điền từ hướng dẫn của hãng. Luật có ghi nguồn và lý do. | KiCad và Python đi kèm KiCad (đã kiểm trên 10.0.1) |
| [kicad-jlc-fab](skills/kicad-jlc-fab/SKILL.md) | Xuất gói đặt JLCPCB từ KiCad bằng một lệnh (Gerber + drill nén zip, BOM và CPL đúng cột JLC), rồi đối chiếu BOM với CPL, dòng thiếu mã LCSC, linh kiện mặt dưới và linh kiện hàn tay, dấu cực trên lụa so với schematic, via tính phí, và đi cùng người đặt qua từng tab của trang đặt hàng JLCPCB. | KiCad có `kicad-cli` và Python đi kèm KiCad |
| [kicad-lcsc-library](skills/kicad-lcsc-library/SKILL.md) | Lấy symbol, footprint và model 3D theo mã LCSC vào thư viện riêng của dự án bằng easyeda2kicad, đăng ký vào bảng thư viện của dự án, rồi kiểm số chân so với số pad, bước chân và cỡ pad so với tên footprint, courtyard và đường dẫn model 3D. | Python 3 có `easyeda2kicad`, KiCad |
| [kicad-thermal-sim](skills/kicad-thermal-sim/SKILL.md) | Mô phỏng nhiệt xác lập 3D cho board KiCad bằng KiTherm, chạy bằng dòng lệnh: bảng công suất (ghi nguồn của từng con số) thành file dự án, chia lưới, giải, báo nhiệt độ, độ tăng nhiệt và nhiệt trở từng linh kiện, ghi rõ là số mô phỏng chưa đo. Có thông số lưới và các bẫy gặp trên một board 2 lớp thật. | KiTherm v0.2.0 (GPL-3.0) trong môi trường Python riêng, KiCad 10 |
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
