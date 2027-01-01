# hw-agent-skills

Agent Skills for KiCad hardware work, written from real board projects. Each folder under `skills/` follows
the open [Agent Skills](https://agentskills.io/specification) format. Tiếng Việt: [bên dưới](#tiếng-việt).

| Step | Skill | What it does |
|---|---|---|
| Library | [kicad-lcsc-library](skills/kicad-lcsc-library/SKILL.md) | Symbol, footprint and 3D model from an LCSC number into the project library, then checked |
| Schematic | [kicad-schematic](skills/kicad-schematic/SKILL.md) | Draw and tidy schematics, audit them, prove the netlist did not change |
| Layout | [kicad-pcb-layout](skills/kicad-pcb-layout/SKILL.md) | The agent places and routes, a human approves at three gates |
| Layout | [ddr-layout-review](skills/ddr-layout-review/SKILL.md) | DRAM bus lengths measured per chip against the vendor guide |
| Check | [kicad-thermal-sim](skills/kicad-thermal-sim/SKILL.md) | Steady-state 3D thermal simulation with KiTherm; quick check of the cooling under an SoC with an exposed pad |
| Check | [kicad-pdn-sim](skills/kicad-pdn-sim/SKILL.md) | Voltage drop, impedance and load-step budget of the power rails, simulated |
| Check | [kicad-design-review](skills/kicad-design-review/SKILL.md) | Can the board be ordered, and what to fix first |
| Enclosure | [enclosure-cnc-fit](skills/enclosure-cnc-fit/SKILL.md) | Does the board slide into the CNC case, and can the case be milled |
| Order | [kicad-jlc-fab](skills/kicad-jlc-fab/SKILL.md) | Gerber, BOM and CPL for JLCPCB, checked up to the order page |

They do not measure a real board, do not choose fabrication parameters (they ask), and review scripts work on a copy of
the project.

**Install:** link or copy the skill folders into your agent's skills directory, for example `~/.claude/skills/`. Keep them
side by side: some call scripts of another. Requirements are in each `SKILL.md`.

**Validated** on KiCad 10.0.1 and 10.0.6, Windows 11. Boards and results: [VALIDATION.md](VALIDATION.md).

**Layout of a skill:** `SKILL.md` holds the workflow, `references/` the rules, checklists and traps read only when needed,
`scripts/` the tools.

## Tiếng Việt

Bộ Agent Skill cho việc phần cứng bằng KiCad, viết ra từ những dự án board thật.

| Bước | Skill | Làm gì |
|---|---|---|
| Thư viện | [kicad-lcsc-library](skills/kicad-lcsc-library/SKILL.md) | Lấy symbol, footprint, model 3D theo mã LCSC vào thư viện dự án rồi tự kiểm |
| Schematic | [kicad-schematic](skills/kicad-schematic/SKILL.md) | Vẽ và dọn schematic, soát lỗi vẽ, chứng minh netlist không đổi |
| Layout | [kicad-pcb-layout](skills/kicad-pcb-layout/SKILL.md) | Agent đặt linh kiện và đi dây, người duyệt ở ba cổng |
| Layout | [ddr-layout-review](skills/ddr-layout-review/SKILL.md) | Đo độ dài bus DRAM tới từng chip, so với hướng dẫn của hãng |
| Kiểm | [kicad-thermal-sim](skills/kicad-thermal-sim/SKILL.md) | Mô phỏng nhiệt xác lập 3D bằng KiTherm; kiểm nhanh tản nhiệt dưới SoC có pad giữa |
| Kiểm | [kicad-pdn-sim](skills/kicad-pdn-sim/SKILL.md) | Mô phỏng nguồn: sụt áp, trở kháng, tải nhảy so với giới hạn của chip |
| Kiểm | [kicad-design-review](skills/kicad-design-review/SKILL.md) | Board đặt được chưa, phải sửa gì trước |
| Vỏ | [enclosure-cnc-fit](skills/enclosure-cnc-fit/SKILL.md) | Mô phỏng lắp board vào vỏ nhôm CNC, soát góc dao không vào được |
| Đặt hàng | [kicad-jlc-fab](skills/kicad-jlc-fab/SKILL.md) | Xuất Gerber, BOM, CPL cho JLCPCB và kiểm tới tận trang đặt hàng |

Các skill không đo board thật, không tự chọn thông số đặt hàng (sẽ hỏi lại), và script soát chạy trên bản chép.

**Cài đặt:** liên kết hoặc chép các thư mục skill vào thư mục skill của agent, ví dụ `~/.claude/skills/`. Nên đặt cạnh nhau
vì có skill gọi script của skill khác. Đã kiểm trên KiCad 10.0.1 và 10.0.6, Windows 11; chi tiết ở [VALIDATION.md](VALIDATION.md).

## License

MIT. See [LICENSE](LICENSE).
