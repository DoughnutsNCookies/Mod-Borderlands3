"""The best rolls for each item you can pick, for Zane with SNTNL.

Each item has the parts to leave in the draw, by the number the game gives that kind of part. Kinds
that make no real difference are left to chance. How these were chosen, from the
game's own numbers:

- Parts that add shots or pellets first (they cost more ammo), then damage, critical damage for guns
  that live on it, fire rate, and magazine size.
- No element where a gun can go without: an element takes 15 to 25% off its damage, and the anointment
  adds cryo on top anyway. Otherwise cryo, which loses the least, with shock for shields where a gun
  has two.
- The sight whose zoom is closest to 2x, or 6x on a sniper rifle, as Sean likes them.
- Anointments are the ones Zane players agree on. Guns: 100% bonus cryo damage while SNTNL is out.
  Grenades: 25% more of all damage after a throw. Shields: whatever they do when they break or fill,
  each time an action skill starts.
"""

from __future__ import annotations

SNTNL_CRYO = "GPart_Operative_DroneActiveBonusDamage"
GRENADE_THROWN = "GPart_EG_GrenadeThrow_GlobalDamage"
SKILL_START = "GPart_All_SkillStart_OverchargeShield"
SKILL_END_CRYO = "GPart_EG_SkillEndBonusEleDamage_Cryo"

NOTHING = "None"  # what the game calls having no part of a kind


def named(prefix: str, kinds: dict[int, str]) -> dict[int, list[str]]:
    return {k: [n if n == NOTHING else prefix + n for n in names.split()] for k, names in kinds.items()}


MAL_SR, JAK_SR, DAL_SR, VLA_SR = "Part_MAL_SR_", "Part_SR_JAK_", "Part_SR_DAL_", "Part_SR_VLA_"
MAL_PS, VLA_PS, TOR_PS, COV_PS = "Part_PS_MAL_", "Part_PS_VLA_", "Part_PS_TOR_", "Part_PS_COV_"
HYP_SG, TED_SG = "Part_SG_Hyp_", "Part_SG_TED_"
VLA_AR, DAL_AR, JAK_AR = "Part_AR_VLA_", "Part_DAL_AR_", "Part_AR_JAK_"
MAL_SM, TED_SM, DAL_SM = "Part_SM_MAL_", "Part_SM_TED_", "Part_SM_DAL_"
VLA_HW, TOR_HW, COV_HW = "Part_HW_VLA_", "Part_HW_TOR_", "Part_HW_COV_"
GRENADE, SHIELD, STAT = "GM_Part_", "Part_Shield_Aug_", "Artifact_Part_Stats_"

VLA_LAUNCHER = named(
    VLA_HW,
    {1: "Body_A Body_B Body_C", 4: "Grip_03", 5: "Tail_03", 6: "Shoulder_02", 7: "Scope_02", 9: "Mag_03", 10: "Elemental_Cryo"},
)
MAL_SMG = named(MAL_SM, {1: "Body_A Body_B Body_C", 4: "Scope_02", 6: "Grip_01", 8: "Stock_03"})

PARTS: dict[str, dict[int, list[str]]] = {
    # Sniper rifles
    "Complex Root": named(
        MAL_SR,
        {
            4: "Grip_01",
            6: "Foregrip_01",
            7: "Mag_03",
            8: "Scope_03",
            9: "Scope_03_A Scope_03_B",
            10: "Ele_Primary_Cryo",
            11: "Ele_Secondary_Shock",
        },
    ),
    "Skullmasher": named(
        JAK_SR,
        {
            2: "Barrel_03",
            3: "Barrel_03_A Barrel_03_B",
            4: "Mag_01",
            6: "Scope_02",
            7: "Scope_02_A Scope_02_B",
            8: "Stock_03",
            9: "Stock_03_A",
            10: "Foregrip_03",
        },
    ),
    "Sand Hawk": named(
        DAL_SR,
        {
            1: "Body_A Body_B Body_C",
            3: "Barrel_03_A Barrel_03_B Barrel_03_C",
            4: "Mag_03",
            5: "Grip_03",
            6: "Grip_03_A",
            7: "Foregrip_03",
            8: "Bolt_A",
            12: "Auto_Burst",
            13: "Ele_Cryo",
        },
    ),
    "Boogeyman": named(VLA_SR, {4: "Grip_05", 5: "Foregrip_03", 6: "Mag_02", 7: "Scope_01", 12: "Elemental_Cryo"}),
    "Lyuda": named(
        VLA_SR,
        {
            4: "Grip_05",
            5: "Foregrip_03",
            6: "Mag_02",
            7: "Scope_01",  # the second one has 5% more damage, but only 4.8x
            8: "Scope_01_A Scope_01_B",
            12: NOTHING,
        },
    ),
    # Pistols
    "Free Radical": named(
        MAL_PS,
        {
            1: "Body_01",
            3: "Barrel_03_A Barrel_03_B Barrel_03_C",
            4: "Grip_04",
            5: "Hammer_05",
            6: "Mag_03",
            7: "Mag_03_A",
            8: "Scope_03",
        },
    ),
    "Light Show": named(
        VLA_PS,
        {
            1: "Slide_01",
            3: "Barrel_01_A Barrel_01_B Barrel_01_C",
            5: "SlideCap_01",
            6: "Mag_03_B",
            7: "Grip_02",
            8: "GripMod_A",
            9: "Rail_02",
            10: "Scope_03",
            14: NOTHING,
        },
    ),
    "Unkempt Harold": named(
        TOR_PS, {1: "Body_A Body_B Body_C Body_D", 4: "Grip_02", 5: "Stock_01", 6: "Hammer_03", 8: "Scope_01", 9: NOTHING}
    ),
    "Tizzy": named(COV_PS, {6: "Grip_02", 7: "Stock_02_Tizzy", 9: "Ele_Cryo"}),
    "Beacon": named(
        MAL_PS,
        {
            1: "Body_01",
            3: "Barrel_03_A Barrel_03_B Barrel_03_C",
            4: "Grip_04",
            5: "Hammer_05",
            6: "Mag_03",
            7: "Mag_03_A",
            8: "Scope_03",
            9: "Elemental_Primary_Cryo",
            10: "Elemental_Secondary_Shock",
        },
    ),
    # Shotguns
    # Grip_01 doubles the pellets but takes 2 bullets a shot, which empties it before it can refill itself.
    "The Butcher": named(HYP_SG, {4: "Foregrip_02", 5: "Grip_02", 7: "Scope_02", 8: NOTHING}),
    "Hellwalker": {},  # always the same gun
    "Anarchy": named(
        TED_SG, {3: "Barrel_01_A Barrel_01_B Barrel_01_C", 4: "Grip_01", 5: "Foregrip_04", 6: "Scope_01", 8: NOTHING}
    ),
    "Heart Breaker": named(
        HYP_SG,
        {
            1: "Body_01_A Body_01_B Body_01_C",
            4: "Foregrip_01",
            5: "Grip_01",
            6: "Mag_02",
            7: "Scope_02",
            8: "Ele_Cryo",
            9: "Shield_03",
        },
    ),
    "Convergence": named(
        HYP_SG,
        {
            1: "Body_01_A Body_01_B Body_01_C",
            3: "Barrel_02_A Barrel_02_B Barrel_02_C",
            4: "Foregrip_01",
            5: "Grip_01",
            6: "Mag_02",
            7: "Scope_02",
            8: NOTHING,
            9: "Shield_03",
        },
    ),
    # Assault rifles
    "Monarch": named(
        VLA_AR,
        {
            1: "Body_A Body_C Body_D",
            3: "Barrel_03_A Barrel_03_B Barrel_03_C",
            6: "Grip_04",
            8: "Foregrip_03",
            10: "Rail_02",
            12: NOTHING,
        },
    ),
    "Soulrender": named(
        DAL_AR,
        {
            3: "Barrel_02_A Barrel_02_B Barrel_02_C",
            4: "Bolt_01",
            5: "Foregrip_02",
            6: "Grip_04",
            7: "Magazine_03",
            8: "Rail_01",  # the fourth one has no room for a sight
            9: "Scope_01",
            10: "Auto_Burst",
            11: NOTHING,
        },
    ),
    "Blade Fury": named(
        JAK_AR, {1: "Trigger_04_BladeFury", 6: "Foregrip_04", 7: "Stock_03", 8: "StockMod_03", 9: "Scope_01"}
    ),
    "O.P.Q. System": {
        **named("Part_ATL_AR_", {1: "Body_A Body_B Body_C"}),
        **named(
            "Part_AR_ATL_",
            {3: "Barrel_02_A Barrel_02_B Barrel_02_C", 5: "Mag_03", 6: "Grip_04", 7: "Foregrip_01", 8: "Scope_01"},
        ),
    },
    "Rowan's Call": named(JAK_AR, {3: "Rowan_Ele_Fire", 4: "Bolt_01", 7: "Stock_01", 8: "StockMod_01", 9: "Scope_01"}),
    # SMGs
    "Plasma Coil": named(MAL_SM, {4: "Scope_02", 5: "Mag_03_PlasmaCoil", 6: "Grip_01", 8: "Stock_03"}),
    "Flipper": {**MAL_SMG, 9: ["Part_SM_Mal_ElemPrimary_02_Cryo"], 10: ["Part_SM_Mal_ElemSecondary_03_Shock"]},
    "Needle Gun": named(TED_SM, {4: "Scope_01", 6: "Foregrip_04", 7: "Grip_04", 8: NOTHING}),
    "D.N.A.": MAL_SMG,
    "Blood-Starved Beast": named(
        DAL_SM,
        {
            1: "Body_A Body_B Body_C",
            4: "Bolt_01",
            5: "Rail_01",
            6: "Scope_02",
            7: "Mag_03",
            8: "Foregrip_04",
            9: "Grip_01",
            10: "Stock_03",
            11: "Ele_Cryo",
            13: "Auto_Burst",
        },
    ),
    # Rocket launchers
    "Backburner": VLA_LAUNCHER,
    "Kickcharger": VLA_LAUNCHER,
    "Plaguebearer": named(TOR_HW, {4: "Grip_03", 8: "Scope_03", 9: "Ele_Cryo"}),
    "Hive": named(TOR_HW, {4: "Grip_03", 8: "Scope_03", 9: "Ele_Corr"}),  # it only comes in corrosive and radiation
    "Yellowcake": named(COV_HW, {4: "Grip_03", 5: "Starter_03", 6: "Tail_03", 7: "Engine_03", 8: "Scope_01"}),
    # Grenades
    "It's Piss": {},
    "Hex": named(GRENADE, {1: "Element_05_Cryo", 4: "Behavior_06_MIRV Behavior_22_Divider"}),
    "Hunter-Seeker": named(GRENADE, {1: "Element_05_Cryo", 4: "Behavior_22_Divider Behavior_22_Divider"}),
    "Fish Slap": named(
        GRENADE, {1: "Element_01_Normal", 4: "Behavior_23_Roider Behavior_23_Roider Behavior_23_Roider"}
    ),
    "Ghast Call": named(GRENADE, {4: "Behavior_22_Divider Behavior_23_Roider"}),
    # Shields. Which extras are best is a matter of taste. These add health and speed (Zane's Violent
    # Momentum turns speed into damage), or keep full the ones that work while they're full.
    "Re-Volter": named(SHIELD, {3: "Vagabond Healthy Adaptive"}),
    "Old God": {
        **named(SHIELD, {3: "Vagabond RechargeRate RechargeDelay"}),
        4: ["Shield_Part_Element_Cryo_OldGod"],  # it boosts its own element
    },
    "Infernal Wish": named(SHIELD, {3: "RechargeRate RechargeDelay"}),
    "Stop-Gap": named(SHIELD, {3: "Healthy Adaptive"}),
    "Super Soldier": named(SHIELD, {3: "RechargeRate RechargeDelay"}),
    # Artifacts. The Company Man's own stats have the brand in their
    # names. These are +50% damage, +50% critical damage and +40% fire rate with that brand.
    "The Company Man": {
        3: [f"{STAT}CompanyMan_{{0}}_{stat}" for stat in ("Damage2", "CritDamage2", "FireRate")],
        **named(STAT, {4: "CryoDamage_2 AreaDamage MagazineSize"}),
    },
    "The Pearl of Ineffable Knowledge": named(STAT, {4: "MagazineSize FireRate"}),
    "Toboggan": named(STAT, {3: "Frozen", 4: "AreaDamage Movespeed"}),
    "Victory Rush": {
        2: ["Artifact_Part_Ability_Snowdrift"],
        **named(STAT, {3: "Frozen", 4: "AreaDamage MagazineSize"}),
    },
    "Shlooter": named(STAT, {3: "Lucky", 4: "AreaDamage MagazineSize"}),
}

# Everything else that can have one gets SNTNL_CRYO.
ANOINTMENTS: dict[str, str] = {
    "It's Piss": GRENADE_THROWN,
    "Hex": GRENADE_THROWN,
    "Hunter-Seeker": GRENADE_THROWN,
    "Fish Slap": GRENADE_THROWN,
    "Re-Volter": SKILL_START,
    "Stop-Gap": SKILL_START,
    "Super Soldier": SKILL_START,
    # These two work while they're full, so breaking them early is no use.
    "Old God": SKILL_END_CRYO,
    "Infernal Wish": SKILL_END_CRYO,
}
