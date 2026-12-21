# Media tuning cheat sheet

Node-level parameter blocks decoded from `stream.bin`.

| Node | Mode | Kind | Offset | Size | Notes |
|---|---:|---|---:|---:|---|
| Eq0Media | 0 | eq | 0x2446 | 200 | global +0 dB |
| Eq0Media | 1 | eq | 0x2446 | 200 | global +0 dB |
| EQ74Media | 0 | eq | 0x250e | 200 | global +2 dB |
| EQ74Media | 1 | eq | 0x250e | 200 | global +2 dB |
| EQ75Media | 0 | eq | 0x25d6 | 200 | global +7 dB |
| EQ75Media | 1 | eq | 0x269e | 200 | global +7 dB |
| EQ76Media | 0 | eq | 0x2766 | 200 | global +0 dB |
| EQ76Media | 1 | eq | 0x282e | 200 | global +0 dB |
| EQ77Media | 0 | eq | 0x28f6 | 200 | global +17.7 dB |
| EQ77Media | 1 | eq | 0x28f6 | 200 | global +17.7 dB |
| EQ80Media | 0 | eq | 0x29be | 200 | global +0 dB |
| EQ80Media | 1 | eq | 0x2a86 | 200 | global +0 dB |
| DynamicMedia | 0 | dynamic_eq | 0x2fa7 | 216 | n_section 1 |
| DynamicMedia | 1 | dynamic_eq | 0x307f | 216 | n_section 1 |
| DynamicEQMedia | 0 | dynamic_eq | 0x3157 | 216 | n_section 2 |
| DynamicEQMedia | 1 | dynamic_eq | 0x3157 | 216 | n_section 2 |
| EffectDev1Media | 0 | effect_dev0 | 0x3299 | 64 | user_effect_tool_param |
| EffectDev1Media | 1 | effect_dev0 | 0x32d9 | 64 | user_effect_tool_param |
| EffectDev2Media | 0 | effect_dev0 | 0x3319 | 64 | user_effect_tool_param |
| EffectDev2Media | 1 | effect_dev0 | 0x3359 | 64 | user_effect_tool_param |
| Gain3Media | 0 | gain | 0x3399 | 12 | gain -11 dB, bypass 0 |
| Gain3Media | 1 | gain | 0x3399 | 12 | gain -11 dB, bypass 0 |
| Gain4Media | 0 | gain | 0x33a5 | 12 | gain -15 dB, bypass 0 |
| Gain4Media | 1 | gain | 0x33a5 | 12 | gain -15 dB, bypass 0 |
| VBassMedia | 0 | virtual_bass | 0x33b1 | 48 | bypass 1 |
| VBassMedia | 1 | virtual_bass | 0x33b1 | 48 | bypass 1 |
| HarmonicMedia | 0 | harmonic_exciter | 0x2f8f | 24 | bypass 1 |
| HarmonicMedia | 1 | harmonic_exciter | 0x2f8f | 24 | bypass 1 |
| StereoWide88E51 | 0 | stereo_widener | 0x327f | 12 | bypass 1 |
| StereoWide88E51 | 1 | stereo_widener | 0x327f | 12 | bypass 1 |
| NoiseGateMedia | 0 | noise_gate | 0x33e1 | 20 | bypass 1 |
| NoiseGateMedia | 1 | noise_gate | 0x33e1 | 20 | bypass 1 |
| MDRC1Media | 0 | mdrc | 0x3960 | 388 | bypass 1 |
| MDRC1Media | 1 | mdrc | 0x3960 | 388 | bypass 1 |
| MDRC2Media | 0 | mdrc | 0x3ae4 | 388 | bypass 1 |
| MDRC2Media | 1 | mdrc | 0x3ae4 | 388 | bypass 1 |
| Vol_BtmMusic | 0 | volume_table | 0x322f | 80 | volume curve |
| Vol_BtmMusic | 1 | volume_table | 0x322f | 80 | volume curve |
| ChannelMeBF8E10 | 0 | channel_merge | 0x33f5 | 4 |  |
| ChannelMeBF8E10 | 1 | channel_merge | 0x33f5 | 4 |  |
| ChannelMeBF8E11 | 0 | channel_merge | 0x33f5 | 4 |  |
| ChannelMeBF8E11 | 1 | channel_merge | 0x33f5 | 4 |  |
| EnergyDete | 0 | form_raw | 0x328b | 14 |  |
| EnergyDete | 1 | form_raw | 0x328b | 14 |  |

## EQ node band tables

### Eq0Media
- mode 0 @0x2446 global +0 dB
  | Band | Type | Freq | Gain | Q |
  |---:|---:|---:|---:|---:|
  | 0 | 2 | 25 | +0 | 0.7 |
  | 1 | 2 | 53 | +0 | 0.7 |
  | 2 | 2 | 112 | +0 | 0.7 |
  | 3 | 2 | 238 | +0 | 0.7 |
  | 4 | 2 | 505 | +0 | 0.7 |
  | 5 | 2 | 1070 | +0 | 0.7 |
  | 6 | 2 | 2268 | +0 | 0.7 |
  | 7 | 2 | 4807 | +0 | 0.7 |
  | 8 | 2 | 10190 | +0 | 0.7 |
  | 9 | 2 | 21599 | +0 | 0.7 |
  | 10 | 7 | 40 | +0 | 0.7 |
  | 11 | 8 | 18000 | +0 | 0.7 |
- mode 1 @0x2446 global +0 dB
  | Band | Type | Freq | Gain | Q |
  |---:|---:|---:|---:|---:|
  | 0 | 2 | 25 | +0 | 0.7 |
  | 1 | 2 | 53 | +0 | 0.7 |
  | 2 | 2 | 112 | +0 | 0.7 |
  | 3 | 2 | 238 | +0 | 0.7 |
  | 4 | 2 | 505 | +0 | 0.7 |
  | 5 | 2 | 1070 | +0 | 0.7 |
  | 6 | 2 | 2268 | +0 | 0.7 |
  | 7 | 2 | 4807 | +0 | 0.7 |
  | 8 | 2 | 10190 | +0 | 0.7 |
  | 9 | 2 | 21599 | +0 | 0.7 |
  | 10 | 7 | 40 | +0 | 0.7 |
  | 11 | 8 | 18000 | +0 | 0.7 |

### EQ74Media
- mode 0 @0x250e global +2 dB
  | Band | Type | Freq | Gain | Q |
  |---:|---:|---:|---:|---:|
  | 0 | 2 | 14000 | +4.6 | 2 |
  | 1 | 2 | 16000 | +5 | 2 |
  | 2 | 2 | 7000 | -2 | 2 |
  | 3 | 2 | 4502 | -1 | 4 |
  | 4 | 2 | 10900 | +1.5 | 5.5 |
  | 5 | 2 | 4870 | -1 | 5 |
  | 6 | 2 | 8560 | -1 | 4 |
  | 7 | 2 | 13000 | +0 | 0.7 |
  | 8 | 2 | 18000 | -4 | 6 |
  | 9 | 2 | 21599 | +0 | 0.7 |
  | 10 | 7 | 4000 | +3 | 0 |
  | 11 | 8 | 18000 | +0 | 0.7 |
- mode 1 @0x250e global +2 dB
  | Band | Type | Freq | Gain | Q |
  |---:|---:|---:|---:|---:|
  | 0 | 2 | 14000 | +4.6 | 2 |
  | 1 | 2 | 16000 | +5 | 2 |
  | 2 | 2 | 7000 | -2 | 2 |
  | 3 | 2 | 4502 | -1 | 4 |
  | 4 | 2 | 10900 | +1.5 | 5.5 |
  | 5 | 2 | 4870 | -1 | 5 |
  | 6 | 2 | 8560 | -1 | 4 |
  | 7 | 2 | 13000 | +0 | 0.7 |
  | 8 | 2 | 18000 | -4 | 6 |
  | 9 | 2 | 21599 | +0 | 0.7 |
  | 10 | 7 | 4000 | +3 | 0 |
  | 11 | 8 | 18000 | +0 | 0.7 |

### EQ75Media
- mode 0 @0x25d6 global +7 dB
  | Band | Type | Freq | Gain | Q |
  |---:|---:|---:|---:|---:|
  | 0 | 2 | 18000 | +6 | 6 |
  | 1 | 2 | 17427 | +0 | 0.7 |
  | 2 | 2 | 112 | +0 | 0.7 |
  | 3 | 2 | 238 | +0 | 0.7 |
  | 4 | 2 | 505 | +0 | 0.7 |
  | 5 | 2 | 1070 | +0 | 0.7 |
  | 6 | 2 | 2268 | +0 | 0.7 |
  | 7 | 2 | 4807 | +0 | 0.7 |
  | 8 | 2 | 7858 | +0 | 0.7 |
  | 9 | 2 | 19806 | +0 | 0.7 |
  | 10 | 7 | 4000 | +2 | 0 |
  | 11 | 8 | 18000 | +0 | 0.7 |
- mode 1 @0x269e global +7 dB
  | Band | Type | Freq | Gain | Q |
  |---:|---:|---:|---:|---:|
  | 0 | 2 | 18000 | +6 | 6 |
  | 1 | 2 | 17427 | +0 | 0.7 |
  | 2 | 2 | 112 | +0 | 0.7 |
  | 3 | 2 | 238 | +0 | 0.7 |
  | 4 | 2 | 505 | +0 | 0.7 |
  | 5 | 2 | 1070 | +0 | 0.7 |
  | 6 | 2 | 4500 | +0 | 0.7 |
  | 7 | 2 | 4807 | +0 | 0.7 |
  | 8 | 2 | 7858 | +0 | 0.7 |
  | 9 | 2 | 19806 | +0 | 0.7 |
  | 10 | 7 | 4000 | +2 | 0 |
  | 11 | 8 | 18000 | +0 | 0.7 |

### EQ76Media
- mode 0 @0x2766 global +0 dB
  | Band | Type | Freq | Gain | Q |
  |---:|---:|---:|---:|---:|
  | 0 | 2 | 800 | -1.5 | 3.5 |
  | 1 | 2 | 3000 | -1.5 | 4.5 |
  | 2 | 2 | 65 | +2.5 | 3 |
  | 3 | 2 | 580 | -3 | 3 |
  | 4 | 2 | 75 | +4 | 2 |
  | 5 | 2 | 2000 | -2 | 2 |
  | 6 | 2 | 120 | +2 | 3 |
  | 7 | 2 | 180 | +2 | 3 |
  | 8 | 2 | 700 | +0.7 | 2 |
  | 9 | 2 | 60 | +4 | 4 |
  | 10 | 7 | 40 | +2 | 0 |
  | 11 | 8 | 4000 | +6 | 0 |
- mode 1 @0x282e global +0 dB
  | Band | Type | Freq | Gain | Q |
  |---:|---:|---:|---:|---:|
  | 0 | 2 | 800 | -1.5 | 3.5 |
  | 1 | 2 | 3000 | -1.5 | 4.5 |
  | 2 | 2 | 65 | +2.5 | 3 |
  | 3 | 2 | 580 | -3 | 3 |
  | 4 | 2 | 75 | +4 | 1.7 |
  | 5 | 2 | 2000 | -2 | 2 |
  | 6 | 2 | 120 | +2 | 3 |
  | 7 | 2 | 180 | +2 | 3 |
  | 8 | 2 | 700 | +0.7 | 2 |
  | 9 | 2 | 60 | +4 | 4 |
  | 10 | 7 | 40 | +2 | 0 |
  | 11 | 8 | 4000 | +6 | 0 |

### EQ77Media
- mode 0 @0x28f6 global +17.7 dB
  | Band | Type | Freq | Gain | Q |
  |---:|---:|---:|---:|---:|
  | 0 | 2 | 150 | -2.5 | 1.5 |
  | 1 | 2 | 200 | -1.2 | 2 |
  | 2 | 2 | 100 | -1.5 | 2.5 |
  | 3 | 2 | 234 | -0.5 | 4 |
  | 4 | 2 | 260 | -0.3 | 4 |
  | 5 | 2 | 85 | -1 | 3.5 |
  | 6 | 2 | 320 | -0.6 | 2.5 |
  | 7 | 2 | 2700 | -1.5 | 4 |
  | 8 | 2 | 10190 | +0 | 0.7 |
  | 9 | 2 | 21599 | +0 | 0.7 |
  | 10 | 7 | 45 | +3 | 0 |
  | 11 | 8 | 4000 | +2 | 0 |
- mode 1 @0x28f6 global +17.7 dB
  | Band | Type | Freq | Gain | Q |
  |---:|---:|---:|---:|---:|
  | 0 | 2 | 150 | -2.5 | 1.5 |
  | 1 | 2 | 200 | -1.2 | 2 |
  | 2 | 2 | 100 | -1.5 | 2.5 |
  | 3 | 2 | 234 | -0.5 | 4 |
  | 4 | 2 | 260 | -0.3 | 4 |
  | 5 | 2 | 85 | -1 | 3.5 |
  | 6 | 2 | 320 | -0.6 | 2.5 |
  | 7 | 2 | 2700 | -1.5 | 4 |
  | 8 | 2 | 10190 | +0 | 0.7 |
  | 9 | 2 | 21599 | +0 | 0.7 |
  | 10 | 7 | 45 | +3 | 0 |
  | 11 | 8 | 4000 | +2 | 0 |

### EQ80Media
- mode 0 @0x29be global +0 dB
  | Band | Type | Freq | Gain | Q |
  |---:|---:|---:|---:|---:|
  | 0 | 2 | 92 | +5.5 | 3 |
  | 1 | 2 | 1200 | -2 | 1.5 |
  | 2 | 2 | 360 | -1.5 | 1.5 |
  | 3 | 2 | 80 | +0 | 0.7 |
  | 4 | 2 | 50 | +5 | 3 |
  | 5 | 2 | 150 | +1.5 | 5 |
  | 6 | 2 | 200 | +1.5 | 3 |
  | 7 | 2 | 3000 | +1.5 | 1 |
  | 8 | 2 | 10190 | +0 | 0.7 |
  | 9 | 2 | 21599 | +0 | 0.7 |
  | 10 | 7 | 40 | +0 | 0.7 |
  | 11 | 8 | 18000 | +0 | 0.7 |
- mode 1 @0x2a86 global +0 dB
  | Band | Type | Freq | Gain | Q |
  |---:|---:|---:|---:|---:|
  | 0 | 2 | 92 | +5.5 | 3 |
  | 1 | 2 | 1200 | -2 | 1.5 |
  | 2 | 2 | 360 | -1.5 | 1.5 |
  | 3 | 4 | 400 | +5 | 0.707 |
  | 4 | 2 | 50 | +5 | 3 |
  | 5 | 2 | 150 | +1.5 | 5 |
  | 6 | 2 | 200 | +1.5 | 3 |
  | 7 | 2 | 3000 | +1.5 | 1 |
  | 8 | 2 | 10190 | +0 | 0.7 |
  | 9 | 2 | 21599 | +0 | 0.7 |
  | 10 | 7 | 40 | +0 | 0.7 |
  | 11 | 8 | 18000 | +0 | 0.7 |

## Dynamic EQ node band tables

### DynamicMedia
- mode 0 @0x2fa7 n_section 1
  | Band | Bypass | Freq | Q | Gain | Attack | Release | Threshold | Range2 | Type | Algorithm | Effect mode | RMS time |
  |---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
  | 0 | 0 | 80 | 3 | +4 | 30 | 300 | -50 | -10 | 2 | 0 | 0 | 0.05 |
- mode 1 @0x307f n_section 1
  | Band | Bypass | Freq | Q | Gain | Attack | Release | Threshold | Range2 | Type | Algorithm | Effect mode | RMS time |
  |---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
  | 0 | 0 | 80 | 2 | +5 | 30 | 300 | -50 | -10 | 2 | 0 | 0 | 0.05 |

### DynamicEQMedia
- mode 0 @0x3157 n_section 2
  | Band | Bypass | Freq | Q | Gain | Attack | Release | Threshold | Range2 | Type | Algorithm | Effect mode | RMS time |
  |---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
  | 0 | 0 | 7000 | 0.7 | +2 | 10 | 300 | -50 | -10 | 3 | 0 | 0 | 0.05 |
  | 1 | 0 | 4700 | 2.8 | +3.5 | 10 | 300 | -50 | -10 | 2 | 0 | 0 | 0.05 |
- mode 1 @0x3157 n_section 2
  | Band | Bypass | Freq | Q | Gain | Attack | Release | Threshold | Range2 | Type | Algorithm | Effect mode | RMS time |
  |---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
  | 0 | 0 | 7000 | 0.7 | +2 | 10 | 300 | -50 | -10 | 3 | 0 | 0 | 0.05 |
  | 1 | 0 | 4700 | 2.8 | +3.5 | 10 | 300 | -50 | -10 | 2 | 0 | 0 | 0.05 |

## EffectDev blocks

### EffectDev1Media
- mode 0 @0x3299
  - int_param: `[500, 500, -10000, -9, 200, 160, 300, 650]`
  - float_param: `[500.0, 700.0, -1500.0, -80.0, -20.0, 15.0, 60.0, -200.0]`
- mode 1 @0x32d9
  - int_param: `[700, 90, -8000, -500, 230, 100, -500, 650]`
  - float_param: `[0.0, 20.0, -1500.0, -80.0, -100.0, -50.0, 88800.0, 1200.0]`

### EffectDev2Media
- mode 0 @0x3319
  - int_param: `[600, 100, -10000, -84, 800, -100, 150000, 950]`
  - float_param: `[100.0, 280.0, -6000.0, -300.0, -500.0, 9.0, 200.0, 200.0]`
- mode 1 @0x3359
  - int_param: `[800, -100, -5000, -84, 230, 300, 150000, 8000]`
  - float_param: `[30.0, 70.0, -2000.0, -100.0, -10.0, -80.0, 60.0, 100.0]`

## Bypassable blocks

- VBassMedia mode 0 @0x33b1 bypass=1 ratio 35, boost 0, fc 50
- VBassMedia mode 1 @0x33b1 bypass=1 ratio 35, boost 0, fc 50
- HarmonicMedia mode 0 @0x2f8f bypass=1 wet_hp 100, wet_lp 20000, wet_gain 50, dry_gain 100, type 0
- HarmonicMedia mode 1 @0x2f8f bypass=1 wet_hp 100, wet_lp 20000, wet_gain 50, dry_gain 100, type 0
- StereoWide88E51 mode 0 @0x327f bypass=1 widener 2, intensity 50
- StereoWide88E51 mode 1 @0x327f bypass=1 widener 2, intensity 50
- NoiseGateMedia mode 0 @0x33e1 bypass=1 attack 300, release 5, threshold -90.3
- NoiseGateMedia mode 1 @0x33e1 bypass=1 attack 300, release 5, threshold -90.3
- MDRC1Media mode 0 @0x3960 bypass=1 way_num 2, order 2, low_freq 100, high_freq 1000
- MDRC1Media mode 1 @0x3960 bypass=1 way_num 2, order 2, low_freq 100, high_freq 1000
- MDRC2Media mode 0 @0x3ae4 bypass=1 way_num 2, order 2, low_freq 100, high_freq 1000
- MDRC2Media mode 1 @0x3ae4 bypass=1 way_num 2, order 2, low_freq 100, high_freq 1000

