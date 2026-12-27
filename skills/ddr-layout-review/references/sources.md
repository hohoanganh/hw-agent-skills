# Source documents for the DDR rules and profiles

Every number in `ddr_rules.md` and in the baseline profiles (`profiles/ddr3_an3940.json`,
`profiles/ddr3l_lpddr3_mpu_ds00002814.json`, `profiles/lpddr4_am62x_sprad06c.json`) comes from one of the documents below. The short
name is the one used in the rule tables and in the profiles' `source` field.

The PDFs are not stored in this repository: they belong to their publishers. Download them from
the link, or search for the exact title and document number when no link is given. Links were
checked on 04/12/2026. Numbers marked "one board" are measurements from a single design.

These are baselines. For a real review the SoC vendor's DDR layout guide for the exact chip and
memory type comes first (see `SKILL.md`), and it goes into a profile of its own with its revision.

| Short name | Document | Revision used | Get it | Used for |
|---|---|---|---|---|
| AN3940 | *Hardware and Layout Design Considerations for DDR3 SDRAM Memory Interfaces*, AN3940 | Rev. 6, 11/2013, Freescale (now NXP) | Not at its old NXP address (`nxp.com/docs/en/application-note/AN3940.pdf` returns 404). Search "AN3940 DDR3" on nxp.com or a distributor mirror; check the cover says Rev. 6 | Byte lane, DQS and clock pair matching, fly-by address/command, lead-in, ranks, reference planes, VREF, VTT, termination power, decoupling (`ddr_rules.md` sections 3-7), profile `ddr3_an3940.json` |
| DS00002814 | *SAMA5D2 Layout Recommendations*, application note DS00002814A, section 2.3 DDR Memory | A, Microchip | Search "DS00002814" on microchip.com (the site refuses automated downloads, so the link could not be checked) | Looser limits for DDR3L / LPDDR3 on a low-speed MPU, layer-pair changes (sections 3-6), profile `ddr3l_lpddr3_mpu_ds00002814.json` |
| SPRAAR7 | *High-Speed Interface Layout Guidelines*, SPRAAR7 | G, July 2017, Texas Instruments | https://www.ti.com/lit/pdf/spraar7 (serves the latest revision, J on 04/12/2026: check section numbers against it) | Splits and voids, plane edge distance for diff pairs, ground stitching vias, via stubs (section 6). General high-speed, not DDR-specific |
| SPRAD06C | *AM62x DDR Board Design and Layout Guidelines*, SPRAD06C, LPDDR4 section | C, Texas Instruments | https://www.ti.com/lit/pdf/sprad06 (serves the latest revision: check the tables against it) | LPDDR4 numbers in time (section 9), profile `lpddr4_am62x_sprad06c.json`. Limits of the AM62x, used for comparison only |
| JEDEC | JESD79-3 (DDR3), JESD79-4 (DDR4), JESD209-3 (LPDDR3), JESD209-4 (LPDDR4) | Latest | jedec.org, free download after registration | ZQ resistor value, topology and timing parameters the vendor guides refer to |

## Adding a source

1. Give it a short name and add a row here: exact title, document number, revision, publisher,
   year, link.
2. Cite the short name in the rule row or in the profile's `source` field, with the table, item or
   section the number comes from.
3. A vendor guide for one SoC goes into its own profile, not into `ddr_rules.md`: its numbers
   apply only to that controller.
