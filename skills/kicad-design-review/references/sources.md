# Source documents for the review rules

Every number in `rs485_protection_rules.md` and in the ESD and surge layout table of `electrical_checks.md`
comes from one of the documents below. The short name is the one used in the rule tables.

The PDFs are not stored in this repository: they belong to their publishers. Download them from
the link, or search for the exact title when no link is given. Links were checked on 04/12/2026;
TI's `ti.com/lit/pdf/<number>` form always serves the latest revision, so compare the revision
letter with the one cited here before quoting a page or section number.

When a rule and the current revision disagree, the current revision wins. Fix the rule file and
note the revision you used.

| Short name | Document | Publisher, year | Get it | Used for |
|---|---|---|---|---|
| AN-1057 | *AN-1057 Ten Ways to Bulletproof RS-485 Interfaces*, SNLA049B | Texas Instruments, rev. April 2013 | https://www.ti.com/lit/pdf/snla049 | Unit loads, termination, fail-safe bias formula and the 750 / 130 / 750 ohm example, stubs, ground wire, shield, common-mode range, VOD into 54 ohm (rules file sections 1-3) |
| AXELSON | *Designing RS-485 Circuits*, Jan Axelson | Circuit Cellar, issue 107, June 1999 | Search the title; Circuit Cellar back issues or the author's site | Cable length vs data rate, built-in fail-safe receiver thresholds, unterminated short links, RO pull-up, automatic direction control, isolation (sections 1-3) |
| ISL-OVP | *Over-Voltage Protection for RS-485 Bus Nodes* | Intersil (now Renesas), 2016 | https://www.renesas.com/en/document/whp/over-voltage-protection-rs-485-bus-nodes | TVS breakdown vs common mode and 24 V systems, TVS power vs pulse width, DC miswiring, low VOD of 3 V transceivers (sections 1, 3, 4) |
| BOURNS-485 | *Implementing Advanced Circuit Protection Technologies for RS-485 Ports* | Bourns, 2010 | Search the title on bourns.com | Cable length vs rate table, GDT -> TBU -> TVS stage order, IEC 61000-4-2/4/5 levels (sections 1, 4) |
| SLVA680 | *ESD Protection Layout Guide*, SLVA680 | Texas Instruments | https://www.ti.com/lit/pdf/slva680 | ESD and surge clamp path layout table in `electrical_checks.md` |
| SLAA593 | *ADC Input Protection*, SLAA593 | Texas Instruments, 2013 | https://www.ti.com/lit/pdf/slaa593 | ADC input range, unpowered inputs, clamp diode recovery (section 5) |
| DK-INPUT | *Protecting Inputs in Digital Electronics*, Solutions Cubed | Digi-Key article library, 11/04/2012 | Search the title on digikey.com (articles) | Long-wire ringing measurement, series R, RC filter sizing, Schottky clamps, Zener variant (section 5) |
| SLYY094 | *Overcurrent protection enables more efficient and reliable systems*, SLYY094 | Texas Instruments, 2016 | https://www.ti.com/lit/pdf/slyy094 | Fuse opening speed vs overload ratio (section 6) |
| S14-MP | *Multiple Pulse (MP) Disk Varistors, S14* product brief | EPCOS (now TDK), 2010 | Search "S14K275 MP" on tdk-electronics.tdk.com | Varistor RMS rating, clamp voltage, repetitive surge life, average power (section 6) |
| B82721 | B82721 current-compensated ring core double chokes, data sheet | EPCOS (now TDK) | Search "B82721" on tdk-electronics.tdk.com | Choke current derating with temperature, inductance drop at rated current (section 6) |

## Adding a source

1. Give it a short name and add a row here: exact title, document number, revision, publisher,
   year, link.
2. Cite the short name in the rule row, with the section or figure the number comes from.
3. A rule you cannot trace to a document is marked *practice* in the rule table, not given a
   made-up source.
