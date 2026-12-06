"""Phase 0 gate: Helion constants in config.py match FaithfulHelionSpec.md §5 and [H-12]."""

import config as cfg


def test_physical_constants_match_spec_section_5() -> None:
    assert cfg.HELION_MU_0 == 1.25663706e-6
    assert cfg.HELION_K_B == 1.380649e-23
    assert cfg.HELION_E == 1.602176634e-19
    assert cfg.HELION_KEV_J == 1.602176634e-16
    assert cfg.HELION_ALPHA == 1 / 137.035999
    assert cfg.HELION_M_E == 9.1093837e-31
    assert cfg.HELION_M_D == 3.343583e-27
    assert cfg.HELION_M_T == 5.007357e-27
    assert cfg.HELION_M_HE3 == 5.008234e-27


def test_charge_numbers_match_spec_section_5() -> None:
    assert (cfg.HELION_Z_D, cfg.HELION_Z_T, cfg.HELION_Z_HE3) == (1, 1, 2)


def test_fusion_energies_mev_match_spec_section_5() -> None:
    assert cfg.HELION_E_DHE3_MEV == 18.35
    assert cfg.HELION_E_DDN_MEV == 3.27
    assert cfg.HELION_E_DDP_MEV == 4.03
    assert cfg.HELION_E_DT_MEV == 17.59


def test_radiation_transport_constants_match_spec_section_5() -> None:
    assert cfg.HELION_C_BREM == 5.35e-37
    assert cfg.HELION_C_TAU == 2.5e-5


def test_bosch_hale_dd_n_branch_matches_h12_table() -> None:
    bh = cfg.HELION_BH_DD_N
    assert bh["C1"] == 5.43360e-12
    assert bh["C2"] == 5.85778e-3
    assert bh["C3"] == 7.68222e-3
    assert bh["C4"] == 0.0
    assert bh["C5"] == -2.96400e-6
    assert bh["C6"] == 0.0
    assert bh["C7"] == 0.0
    assert bh["m_r_c2_keV"] == 937814.0
    assert bh["B_G_keV_sqrt"] == 31.3970
    assert bh["T_min_keV"] == 0.2
    assert bh["T_max_keV"] == 100.0


def test_bosch_hale_dd_p_branch_matches_h12_table() -> None:
    bh = cfg.HELION_BH_DD_P
    assert bh["C1"] == 5.65718e-12
    assert bh["C2"] == 3.41267e-3
    assert bh["C3"] == 1.99167e-3
    assert bh["C4"] == 0.0
    assert bh["C5"] == 1.05060e-5
    assert bh["C6"] == 0.0
    assert bh["C7"] == 0.0
    assert bh["m_r_c2_keV"] == 937814.0
    assert bh["B_G_keV_sqrt"] == 31.3970
    assert bh["T_min_keV"] == 0.2
    assert bh["T_max_keV"] == 100.0


def test_bosch_hale_he3d_branch_matches_h12_table() -> None:
    bh = cfg.HELION_BH_HE3D
    assert bh["C1"] == 5.51036e-10
    assert bh["C2"] == 6.41918e-3
    assert bh["C3"] == -2.02896e-3
    assert bh["C4"] == -1.91080e-5
    assert bh["C5"] == 1.35776e-4
    assert bh["C6"] == 0.0
    assert bh["C7"] == 0.0
    assert bh["m_r_c2_keV"] == 1124572.0
    assert bh["B_G_keV_sqrt"] == 68.7508
    assert bh["T_min_keV"] == 0.5
    assert bh["T_max_keV"] == 190.0


def test_device_placeholders_are_defined() -> None:
    """Polaris-class public estimates for §2d proprietary inputs."""
    assert cfg.HELION_R_W == 0.5
    assert cfg.HELION_B_W_PEAK == 15.0
    assert cfg.HELION_E_CAP == 5.0e6
    assert cfg.HELION_ETA_DEC == 0.8
    assert cfg.HELION_T_PREHEAT == 1.0
    assert cfg.HELION_FUEL_MIX == (0.5, 0.5)
