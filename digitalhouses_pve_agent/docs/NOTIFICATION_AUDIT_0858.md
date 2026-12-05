# Notification audit — Issue #858

Scope: maintained PVE/PBS templates, original baseline 44687344. Titles below are literal templates, not examples of rendered notifications. Producer groups use EVENTS.md and PBS collector/events. Changes preserve routing and polling. No storage library integration in this issue.

## PVE — canonical RU and manual EN

| Event | Evidence domain | RU before | RU candidate | EN candidate |
| --- | --- | --- | --- | --- |
| agent_cpu_overload_started | Agent CPU overload | ⚠️ PVE: высокая нагрузка агента | ⚠️ PVE: высокая нагрузка агента | ⚠️ PVE: agent CPU overload |
| agent_cpu_overload_cleared | Agent CPU overload | ✅ PVE: нагрузка агента нормализовалась | ✅ PVE: нагрузка агента нормализовалась | ✅ PVE: agent CPU recovered |
| disk_wearout_increased | Disk wear increase | {% if trigger.to_state.attributes.severity == "critical" %}💾🚨 PVE: критический износ диска{% elif trigger.to_state.attributes.severity == "warning" %}💾⚠️ PVE: высокий износ диска{% else %}💾 PVE: увеличился износ диска{% endif %} · {{ trigger.to_state.attributes.object_name }} | {% if trigger.to_state.attributes.severity == "critical" %}💾🚨 PVE: критический износ диска{% elif trigger.to_state.attributes.severity == "warning" %}💾⚠️ PVE: высокий износ диска{% else %}💾 PVE: увеличился износ диска{% endif %} · {{ trigger.to_state.attributes.object_name }} | 💾 PVE: disk wear increased · {{ trigger.to_state.attributes.object_name }} |
| host_oom_detected | OOM | ⚠️ PVE: OOM на хосте | ⚠️ PVE: OOM на хосте | ⚠️ PVE: host OOM |
| lxc_oom_detected | OOM | ⚠️ PVE: OOM · {{ trigger.to_state.attributes.object_name }} | ⚠️ PVE: OOM · {{ trigger.to_state.attributes.object_name }} | ⚠️ PVE: OOM · {{ trigger.to_state.attributes.object_name }} |
| memory_pressure_started | PSI FULL pressure | ⚠️ PVE: Memory Pressure · {{ trigger.to_state.attributes.object_name }} | ⚠️ PVE: Memory Pressure · {{ trigger.to_state.attributes.object_name }} | ⚠️ PVE: Memory Pressure · {{ trigger.to_state.attributes.object_name }} |
| memory_pressure_cleared | PSI FULL pressure | ✅ PVE: Memory Pressure завершён · {{ trigger.to_state.attributes.object_name }} | ✅ PVE: Memory Pressure завершён · {{ trigger.to_state.attributes.object_name }} | ✅ PVE: Memory Pressure cleared · {{ trigger.to_state.attributes.object_name }} |
| storage_nfs_unavailable | NFS | 🛢️🔴 PVE: NFS-хранилище недоступно | 🛢️🔴 PVE: NFS-хранилище недоступно | 🛢️🔴 PVE: NFS storage unavailable |
| storage_nfs_restored | NFS | 🛢️🟢 PVE: NFS-хранилище восстановлено | 🛢️🟢 PVE: NFS-хранилище восстановлено | 🛢️🟢 PVE: NFS storage restored |
| cpu_temperature_high | CPU temperature | 🌡️⚠️ PVE: высокая температура CPU | 🌡️⚠️ PVE: высокая температура CPU | 🌡️⚠️ PVE: high CPU temperature |
| cpu_temperature_normal | CPU temperature | 🌡️✅ PVE: температура CPU в норме | 🌡️✅ PVE: температура CPU в норме | 🌡️✅ PVE: CPU temperature normal |
| cpu_throttling_started | CPU throttling | ⚙️⚠️ PVE: CPU throttling | ⚙️⚠️ PVE: CPU throttling | ⚙️⚠️ PVE: CPU throttling |
| cpu_throttling_cleared | CPU throttling | ⚙️✅ PVE: CPU throttling прекратился | ⚙️✅ PVE: CPU throttling прекратился | ⚙️✅ PVE: CPU throttling cleared |
| storage_usage_high | Storage usage | 💾⚠️ PVE: заполнение хранилища {{ trigger.to_state.attributes.object_name }} | 💾⚠️ PVE: заполнение хранилища {{ trigger.to_state.attributes.object_name }} | 💾⚠️ PVE: storage {{ trigger.to_state.attributes.object_name }} usage high |
| storage_usage_normal | Storage usage | 💾✅ PVE: хранилище {{ trigger.to_state.attributes.object_name }} в норме | 💾✅ PVE: заполнение {{ trigger.to_state.attributes.object_name }} ниже порога | 💾✅ PVE: storage {{ trigger.to_state.attributes.object_name }} usage below threshold |
| disk_temperature_high | Disk temperature | 🌡️⚠️ PVE: высокая температура {{ trigger.to_state.attributes.object_name }} | 🌡️⚠️ PVE: высокая температура {{ trigger.to_state.attributes.object_name }} | 🌡️⚠️ PVE: high temperature {{ trigger.to_state.attributes.object_name }} |
| disk_temperature_normal | Disk temperature | 🌡️✅ PVE: температура {{ trigger.to_state.attributes.object_name }} в норме | 🌡️✅ PVE: температура {{ trigger.to_state.attributes.object_name }} в норме | 🌡️✅ PVE: temperature {{ trigger.to_state.attributes.object_name }} normal |
| gpu_temperature_high | GPU temperature | 🎮🌡️⚠️ PVE: высокая температура {{ trigger.to_state.attributes.object_name }} | 🎮🌡️⚠️ PVE: высокая температура {{ trigger.to_state.attributes.object_name }} | 🎮🌡️⚠️ PVE: high temperature {{ trigger.to_state.attributes.object_name }} |
| gpu_temperature_normal | GPU temperature | 🎮🌡️✅ PVE: температура {{ trigger.to_state.attributes.object_name }} в норме | 🎮🌡️✅ PVE: температура {{ trigger.to_state.attributes.object_name }} в норме | 🎮🌡️✅ PVE: temperature {{ trigger.to_state.attributes.object_name }} normal |
| fan_control_restore_failed | Fan control restore | 🌀❌ PVE: не восстановлено управление {{ trigger.to_state.attributes.object_name }} | 🌀❌ PVE: не восстановлено управление {{ trigger.to_state.attributes.object_name }} | 🌀❌ PVE: fan control restore failed for {{ trigger.to_state.attributes.object_name }} |
| fan_control_restored | Fan control restore | 🌀✅ PVE: управление {{ trigger.to_state.attributes.object_name }} восстановлено | 🌀✅ PVE: управление {{ trigger.to_state.attributes.object_name }} восстановлено | 🌀✅ PVE: fan control restored for {{ trigger.to_state.attributes.object_name }} |
| disk_smart_failed | SMART | 💾🔴 PVE: SMART CRITICAL {{ trigger.to_state.attributes.object_name }} | 💾🔴 PVE: SMART сообщает FAILED · {{ trigger.to_state.attributes.object_name }} | 💾🔴 PVE: SMART reports FAILED · {{ trigger.to_state.attributes.object_name }} |
| disk_smart_restored | SMART | 💾✅ PVE: SMART {{ trigger.to_state.attributes.object_name }} в норме | 💾✅ PVE: SMART снова PASSED · {{ trigger.to_state.attributes.object_name }} | 💾✅ PVE: SMART reports PASSED again · {{ trigger.to_state.attributes.object_name }} |
| disk_unsafe_shutdowns_increased | Unsafe shutdown counter | 💾⚠️ PVE: некорректное выключение диска · {{ trigger.to_state.attributes.object_name &#124; default('Диск', true) }} | 💾⚠️ PVE: рост SMART-счётчика некорректных отключений · {{ trigger.to_state.attributes.object_name &#124; default('Диск', true) }} | 💾⚠️ PVE: SMART unsafe shutdown counter increased · {{ trigger.to_state.attributes.object_name &#124; default('Disk', true) }} |
| nut_unavailable | NUT | 🔋❌ UPS: NUT недоступен | 🔋❌ UPS: NUT недоступен | 🔋❌ UPS: NUT unavailable |
| nut_restored | NUT | 🔋✅ UPS: связь с NUT восстановлена | 🔋✅ UPS: связь с NUT восстановлена | 🔋✅ UPS: NUT connection restored |
| power_state_unknown | Power state | 🔋⚠️ UPS: состояние питания неизвестно | 🔋⚠️ UPS: состояние питания неизвестно | 🔋⚠️ UPS: power state unknown |
| power_state_restored | Power state | 🔋✅ UPS: состояние питания определено | 🔋✅ UPS: состояние питания определено | 🔋✅ UPS: power state restored |
| line_power_lost | Line power | 🔌⚠️ Электричество отключено | 🔌⚠️ UPS: потеря входного питания | 🔌⚠️ Line power lost |
| line_power_restored | Line power | 🔌✅ Электричество восстановлено | 🔌✅ UPS: входное питание восстановлено | 🔌✅ Line power restored |
| low_battery_started | Low battery | 🔋❗ UPS: низкий заряд батареи | 🔋❗ UPS: низкий заряд батареи | 🔋❗ UPS: low battery |
| low_battery_cleared | Low battery | 🔋✅ UPS: низкий заряд батареи снят | 🔋✅ UPS: низкий заряд батареи снят | 🔋✅ UPS: low-battery warning cleared |
| high_battery_started | High battery | 🔋⚠️ UPS: HIGH BATTERY | 🔋⚠️ UPS: HIGH BATTERY | 🔋⚠️ UPS: HIGH BATTERY |
| high_battery_cleared | High battery | 🔋✅ UPS: HIGH BATTERY снят | 🔋✅ UPS: HIGH BATTERY снят | 🔋✅ UPS: HIGH BATTERY cleared |
| replace_battery_started | Replace battery | 🔋🔴 UPS: требуется замена батареи | 🔋🔴 UPS: сигнал REPLACE BATTERY | 🔋🔴 UPS: REPLACE BATTERY reported |
| replace_battery_cleared | Replace battery | 🔋✅ UPS: предупреждение о замене батареи снято | 🔋✅ UPS: предупреждение о замене батареи снято | 🔋✅ UPS: replace-battery warning cleared |
| bypass_started | Bypass | 🔋⚠️ UPS: включён Bypass | 🔋⚠️ UPS: включён Bypass | 🔋⚠️ UPS: bypass enabled |
| bypass_ended | Bypass | 🔋✅ UPS: Bypass отключён | 🔋✅ UPS: Bypass отключён | 🔋✅ UPS: bypass ended |
| calibration_started | Calibration | 🔋🧪 UPS: начата калибровка | 🔋🧪 UPS: начата калибровка | 🔋🧪 UPS: calibration started |
| calibration_ended | Calibration | 🔋✅ UPS: калибровка завершена | 🔋✅ UPS: калибровка завершена | 🔋✅ UPS: calibration ended |
| output_off | Output | 🔋⏹️ UPS: выход отключён | 🔋⏹️ UPS: выход отключён | 🔋⏹️ UPS: output off |
| output_restored | Output | 🔋✅ UPS: выход восстановлен | 🔋✅ UPS: выход восстановлен | 🔋✅ UPS: output restored |
| overload_started | Overload | 🔋❌ UPS: перегрузка | 🔋❌ UPS: перегрузка | 🔋❌ UPS: overload |
| overload_cleared | Overload | 🔋✅ UPS: перегрузка устранена | 🔋✅ UPS: перегрузка устранена | 🔋✅ UPS: overload cleared |
| trim_started | AVR trim | ⚡⚠️ UPS: включён AVR Trim | ⚡⚠️ UPS: включён AVR Trim | ⚡⚠️ UPS: AVR Trim enabled |
| trim_ended | AVR trim | ⚡ℹ️ UPS: AVR Trim отключён | ⚡ℹ️ UPS: AVR Trim отключён | ⚡✅ UPS: AVR Trim ended |
| boost_started | AVR boost | ⚡⚠️ UPS: включён AVR Boost | ⚡⚠️ UPS: включён AVR Boost | ⚡⚠️ UPS: AVR Boost enabled |
| boost_ended | AVR boost | ⚡ℹ️ UPS: AVR Boost отключён | ⚡ℹ️ UPS: AVR Boost отключён | ⚡✅ UPS: AVR Boost ended |
| forced_shutdown_started | FSD | 🔋🛑 UPS: начат Forced Shutdown | 🔋🛑 UPS: начат Forced Shutdown | 🔋🛑 UPS: Forced Shutdown started |
| forced_shutdown_cleared | FSD | 🔋✅ UPS: Forced Shutdown завершён | 🔋✅ UPS: Forced Shutdown завершён | 🔋✅ UPS: Forced Shutdown cleared |
| alarm_started | Alarm | 🔋🚨 UPS: активна аварийная сигнализация | 🔋🚨 UPS: активна аварийная сигнализация | 🔋🚨 UPS: alarm active |
| alarm_cleared | Alarm | 🔋✅ UPS: аварийная сигнализация снята | 🔋✅ UPS: аварийная сигнализация снята | 🔋✅ UPS: alarm cleared |
| battery_discharge_level_crossed | Discharge milestones | 🔋⚠️ UPS: заряд {{ trigger.to_state.attributes.current_charge_percent }}% | 🔋⚠️ UPS: заряд {{ trigger.to_state.attributes.current_charge_percent }}% | 🔋⚠️ UPS: charge {{ trigger.to_state.attributes.current_charge_percent }}% |
| battery_fully_charged | Charge completion | 🔋✅ UPS: батарея заряжена | 🔋✅ UPS: батарея заряжена | 🔋✅ UPS: battery charged |
| shutdown_committed | Shutdown commitment | 🔋🛑 PVE: начато аварийное выключение | 🔋🛑 PVE: начато аварийное выключение | 🔋🛑 PVE: emergency shutdown started |
| config_changed | Policy change | 🔋⚙️ UPS: параметры отключения изменены | 🔋⚙️ UPS: параметры отключения изменены | 🔋⚙️ UPS Trigger configuration changed |
| backup_job_failed | Verified backup task failure | backup_title | backup_title | backup_title |

## PBS — canonical RU

| Event | Evidence | Before | Candidate |
| --- | --- | --- | --- |
| backup_failed | Completed task failure; not proof that all backups failed | 🔴 PBS: ошибка резервирования | 🔴 PBS: ошибка резервирования |
| backup_overdue | Per-group freshness policy | 🔴 PBS: просроченная резервная копия | 🔴 PBS: просроченная резервная копия |
| backup_recovered | Fresh snapshot confirmed for same group | ✅ PBS: резервирование восстановлено | ✅ PBS: свежая резервная копия обнаружена |
| service_unavailable | PBS data source unavailable | 🔴 PBS: API недоступен | 🔴 PBS: API недоступен |
| service_recovered | Successful data source read | ✅ PBS: API восстановлен | ✅ PBS: получение данных API восстановлено |
| sync_failed | Job failure | 🔴 PBS: Push Sync завершился с ошибкой | 🔴 PBS: Push Sync завершился с ошибкой |
| sync_overdue | Job freshness policy | 🔴 PBS: Push Sync просрочен | 🔴 PBS: Push Sync просрочен |
| sync_recovered | Confirmed successful or fresh job | ✅ PBS: Push Sync восстановлен | ✅ PBS: успешное выполнение Push Sync подтверждено |
| disk_space_low | Datastore capacity threshold | 🔴 PBS: datastore заполняется | 🔴 PBS: заполнение datastore превысило порог |
| disk_space_recovered | Healthy capacity reading for same datastore | ✅ PBS: место на datastore восстановлено | ✅ PBS: заполнение datastore ниже порога |
| zfs_pool_degraded | Reported pool health not ONLINE; no physical diagnosis | 🔴 PBS: проблема ZFS | 🔴 PBS: состояние ZFS требует внимания |
| zfs_pool_recovered | Same pool confirmed ONLINE; no integrity claim | ✅ PBS: ZFS восстановлен | ✅ PBS: пул ZFS снова ONLINE |
| verify_failed | Verify job failure; no blanket data-loss diagnosis | 🔴 PBS: Verify завершился с ошибкой | 🔴 PBS: Verify завершился с ошибкой |

## Review boundaries

- Raw SMART FAILED is critical evidence from a boolean observation; missing SMART is not recovery. SMART PASSED is not an all-storage health claim. A standalone temperature or NVMe warning does not authorize a disk replacement.
- ZFS status alone does not identify the physical cause. Recovery events report the new ONLINE state; earlier recorded data errors require separate assessment.
- UPS RB reminder is conditional on the problem binary ON; no new timer. A charge-cycle completion is not a guaranteed 100% charge.
- Site-local TrueNAS health notifications are a separate private configuration issue: both the initial and hourly messages must describe pool status, not assert disk failure; never claim no further action solely from a pool state transition. No live site changes.
- Detailed SATA/NCQ, ext4 and ZFS integrity correlation belongs to DH Lib Storage #10. Its hardware gate and integrated agent CPU/disk I/O non-regression gate remain blocked pending a dedicated server; no duplicate readers, SMART collectors or full scans.
- Template audit is not a guarantee of delivery, complete producer coverage or real hardware validation. Existing event and entity IDs remain unchanged.
