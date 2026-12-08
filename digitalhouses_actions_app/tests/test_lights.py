from copy import deepcopy
from datetime import datetime, timezone, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from actions import lights
from actions.catalog import CatalogError
from actions.ingress import save_lights, revision, lighting_readings, solar_elevation, lighting_source
from test_profiles import CAP, SNAP, binding
import test_auto_profiles as auto_tests
from test_ha_native_output import TV
from actions.light_rules import parse_rule

def dt(h):
    return datetime(2026, 11, 28, tzinfo=timezone.utc)+timedelta(hours=h)

def row(dn=True, adaptive=False, color="cct"):
    return {"day_night":dn,"adaptive":adaptive,"color_source":color}

class LightsTests(TestCase):
    def test_both_seasons_reach_same_bounds(self):
        for rise,noon,setting in ((3,9,15),(6,9,12)):
            for h,k in ((rise,0),((rise+noon)/2,.5),(noon,1),((noon+setting)/2,.5),(setting,0)):
                f=lights.curve(dt(h),dt(rise),dt(noon),dt(setting))
                self.assertAlmostEqual(f,k)
                self.assertEqual(lights.adaptive_parameters(CAP,SNAP,f),{"color_temp_kelvin":round(2700+1600*k)})

    def test_bounds_and_no_other_parameters(self):
        snap=deepcopy(SNAP);snap["day"]["color_temp_kelvin"]=6000;snap["night"]["color_temp_kelvin"]=2000
        self.assertEqual(lights.adaptive_parameters(CAP,snap,0),{"color_temp_kelvin":2200})
        self.assertEqual(lights.adaptive_parameters(CAP,snap,1),{"color_temp_kelvin":6000})
        snap["night"]["color_temp_kelvin"]=None
        self.assertIsNone(lights.adaptive_parameters(CAP,snap,.5))

    def test_solar_observation_and_rollover(self):
        clock=lights.SolarClock();clock.reset("UTC")
        attrs={"next_rising":dt(6).isoformat(),"next_noon":dt(12).isoformat(),"next_setting":dt(18).isoformat()}
        clock.observe({"entity_id":"sun.sun","state":"below_horizon","attributes":attrs},dt(5))
        self.assertEqual(clock.factor(dt(5)),0)
        attrs["next_rising"]=dt(30).isoformat()
        clock.observe({"entity_id":"sun.sun","state":"above_horizon","attributes":attrs},dt(9))
        self.assertAlmostEqual(clock.factor(dt(9)),.5)
        attrs["next_noon"]=dt(36).isoformat()
        clock.observe({"entity_id":"sun.sun","state":"above_horizon","attributes":attrs},dt(15))
        self.assertAlmostEqual(clock.factor(dt(15)),.5)
        clock.observe(None)
        self.assertIsNone(clock.factor(dt(15)))

    def test_explicit_color_and_group_overlap(self):
        for bad in (row(color=None),row(adaptive=True,color="rgb")):
            with self.assertRaises(CatalogError):
                lights.validate_target(TV,bad,CAP)
        with self.assertRaises(CatalogError):
            lights.validate({TV:row(adaptive=True,color="rgb")})
        routes={TV:{"base_topic":"z","friendly_name":"a","ieee":"a"},
                "light.group":{"base_topic":"z","friendly_name":"g","kind":"group","members":[{"ieee":"a"}]}}
        self.assertEqual(lights.overlaps({TV:row(),"light.group":row()},routes),{TV,"light.group"})

    def test_ingress_save_roundtrip_and_invalid_revision(self):
        with TemporaryDirectory() as td:
            p=Path(td)/"lights.json"
            app=SimpleNamespace(_scan_lock=threading.Lock(),_mutex=threading.RLock(),
                light_settings={},_lights_path=p,target_catalog={TV:CAP},config={})
            save_lights(app,{"revision":revision({}),"lights":{TV:row(adaptive=True)}})
            self.assertEqual(lights.read(p),app.light_settings)
            with self.assertRaises(CatalogError):
                save_lights(app,{"revision":revision({}),"lights":{}})
            save_lights(app,{"revision":revision(app.light_settings),"lights":{}})
            self.assertEqual(lights.read(p),{})
            p.write_text("invalid")
            with self.assertRaises(ValueError):lights.write(p,{TV:row()})
            self.assertEqual(p.read_text(),"invalid")

    def test_no_binding_required_and_conflicting_presence_is_not_global_conflict(self):
        helper=auto_tests.AutoProfileTests()
        app,ha,sw=helper.app()
        sw["bindings"]={}
        app.config["sensor_bindings"]={"binary_sensor.room":{"enabled":True,"assignments":[
            {"entity_id":TV,"operation":"on","modes":{"day":{"enabled":True,"data":{}},"night":{"enabled":True,"data":{"profile":"night","color_source":"rgb"}}}}
        ]}}
        helper.transition(app)
        ha.execute.assert_called_once_with({"service":"light.turn_on","target":{"entity_id":[TV]},
                                            "data":{"brightness_pct":30,"color_temp_kelvin":2700}})

    def test_unselected_light_never_implicitly_adapts(self):
        helper=auto_tests.AutoProfileTests();app,ha,_=helper.app()
        app.light_settings={}
        helper.transition(app)
        ha.execute.assert_not_called()

    def test_adaptive_only_cct_no_brightness_and_no_off(self):
        helper=auto_tests.AutoProfileTests()
        for state in ("on","off","unavailable"):
            app,ha,_=helper.app(state=state,enabled=False)
            app.light_settings={TV:row(False,True)}
            app.sensor_engine.ready=True
            app.sensor_engine.states[TV]={"entity_id":TV,"state":state}
            snap={**deepcopy(SNAP),"mode":"day"}
            app._home_profile=snap
            with patch.object(app.solar_clock,"factor",return_value=.5):
                app._adapt_home_profile(snap,adaptive_only=True)
            if state=="on":
                ha.execute.assert_called_once_with({"service":"light.turn_on","target":{"entity_id":[TV]},
                    "data":{"color_temp_kelvin":3500}})
            else:ha.execute.assert_not_called()

    def test_adaptive_is_independent_of_home_night_mode(self):
        helper=auto_tests.AutoProfileTests();app,ha,_=helper.app()
        app.light_settings={TV:row(True,True)}
        app.sensor_engine.ready=True
        app.sensor_engine.states[TV]={"entity_id":TV,"state":"on"}
        app._home_profile=deepcopy(SNAP)
        with patch.object(app.solar_clock,"factor",return_value=1):
            app._adapt_home_profile(app._home_profile,adaptive_only=True)
        ha.execute.assert_called_once_with({"service":"light.turn_on","target":{"entity_id":[TV]},
            "data":{"color_temp_kelvin":4300}})

    def test_tick_only_once_per_interval(self):
        helper=auto_tests.AutoProfileTests();app,_,_=helper.app(enabled=False)
        app.light_settings={TV:row(False,True)}
        app.sensor_engine.ready=True
        app._home_profile=deepcopy(SNAP)
        with patch.object(app.solar_clock,"factor",return_value=.5),patch("actions.runtime.time.monotonic",return_value=100):
            app._tick_adaptive();app._tick_adaptive()
        self.assertEqual(app._jobs.qsize(),1)
        self.assertEqual(app._jobs.get_nowait()[3],"ADAPTIVE_CCT")
        self.assertEqual(app._next_adaptive,1900)

    def test_short_interval_takes_effect_without_restart(self):
        helper=auto_tests.AutoProfileTests();app,_,_=helper.app(enabled=False)
        app.light_settings={TV:row(False,True)}
        app.sensor_engine.ready=True
        app._home_profile=deepcopy(SNAP)
        with patch.object(app.solar_clock,"factor",return_value=.5),patch("actions.runtime.time.monotonic",return_value=100) as clock:
            app._tick_adaptive()
            app._jobs.get_nowait();app._jobs.task_done()
            clock.return_value=150
            app.set_adaptive_interval(1)
            self.assertEqual(app._next_adaptive,160)
            app._tick_adaptive()
            self.assertTrue(app._jobs.empty())
            clock.return_value=160
            app._tick_adaptive();app._tick_adaptive()
            self.assertEqual(app._jobs.qsize(),1)
            self.assertEqual(app._next_adaptive,220)

    def test_adaptive_mqtt_only_cct(self):
        import json
        from test_lab_rest_fallback import BASE, PHYSICAL, PHYSICAL_DEVICE, COORD, DEVICE, packet
        from test_mqtt_light_output import light
        from actions.light_routes import _light_features
        helper=auto_tests.AutoProfileTests()
        app,ha,_=helper.app(PHYSICAL,state="on",route=True,enabled=False)
        dev=light(PHYSICAL_DEVICE["ieee_address"],PHYSICAL_DEVICE["friendly_name"])
        app.config["light_routes"][PHYSICAL]["features"]=_light_features(dev)
        app._on_message(None,None,packet(BASE+"/bridge/devices",[{"type":"Coordinator","ieee_address":COORD},DEVICE,dev],True))
        app.target_catalog[PHYSICAL]=CAP
        app.light_settings={PHYSICAL:row(False,True)}
        app.sensor_engine.ready=True
        snap={**deepcopy(SNAP),"mode":"day"}
        app._home_profile=snap
        with patch.object(app.solar_clock,"factor",return_value=.5):
            app._adapt_home_profile(snap,adaptive_only=True)
        payloads=[json.loads(body) for topic,body,_ in app.client.published if topic.endswith("/set")]
        self.assertEqual(payloads,[{"color_temp":286}])
        ha.execute.assert_not_called()

    def test_already_matching_native_parameters_not_sent(self):
        helper=auto_tests.AutoProfileTests();app,ha,_=helper.app()
        app.light_settings={TV:row(False,True)}
        app.sensor_engine.ready=True
        app.sensor_engine.states[TV]={"entity_id":TV,"state":"on"}
        ha.read_domain_state.return_value["attributes"].update(color_mode="color_temp",color_temp_kelvin=3500)
        snap={**deepcopy(SNAP),"mode":"day"};app._home_profile=snap
        with patch.object(app.solar_clock,"factor",return_value=.5):
            app._adapt_home_profile(snap,adaptive_only=True)
        ha.execute.assert_not_called()

    def test_daynight_transition_changes_only_brightness_when_adaptive(self):
        helper=auto_tests.AutoProfileTests();app,ha,_=helper.app()
        app.light_settings={TV:row(True,True)}
        app._accept_home_profile(deepcopy(SNAP),retained=True)
        snap={**deepcopy(SNAP),"mode":"day"};app._accept_home_profile(snap)
        job=app._jobs.get_nowait()
        with patch.object(app.solar_clock,"factor",return_value=.5):
            app._adapt_home_profile(job[6],job[5])
        ha.execute.assert_called_once_with({"service":"light.turn_on","target":{"entity_id":[TV]},
            "data":{"brightness_pct":100}})

    def test_explicit_adjustment_preserves_fixed_presence_owner(self):
        import test_sensor_engine as sensor_tests
        helper=sensor_tests.SensorEngineTests()
        self.addCleanup(helper.doCleanups)
        app,ha,engine=helper.app(profile=False,delay=0)
        helper.activate(app,ha,engine)
        engine.expect_profile(TV,{"brightness_pct":100})
        engine.changed(TV,sensor_tests.state(TV,"on","2026-11-26T08:01:01+00:00",brightness=255))
        self.assertIn(TV,engine.owners)
        ha.read_domain_state.return_value=deepcopy(engine.states[TV])
        engine.changed(sensor_tests.SOURCE,sensor_tests.motion("off"))
        engine.tick()
        self.assertEqual(helper.run_job(app)[0]["state"],"sent")
        self.assertEqual(ha.execute.call_args.args[0]["service"],"light.turn_off")

    def test_independent_policy_fields_fixed_and_global(self):
        policy={"brightness":{"mode":"fixed","value":42},"cct":{"mode":"adaptive"}}
        self.assertEqual(lights.validate({TV:policy}),{TV:policy})
        lights.validate_target(TV,policy,CAP)
        self.assertEqual(lights.parameters(policy,CAP,SNAP,.5),{"brightness_pct":42,"color_temp_kelvin":3500})
        self.assertEqual(lights.parameters(policy,CAP,SNAP,.5,phase="adaptive"),{"color_temp_kelvin":3500})
        self.assertEqual(lights.parameters(policy,CAP,SNAP,.5,phase="day_night"),{})
        self.assertEqual(lights.parameters(policy,CAP,None,None),{"brightness_pct":42})
        rgb={"rgb":{"mode":"fixed","value":[255,20,0]},"brightness":{"mode":"day_night"}}
        self.assertEqual(lights.parameters(rgb,CAP,SNAP,.5),{"rgb_color":[255,20,0],"brightness_pct":30})
        self.assertEqual(lights.parameters(rgb,CAP,SNAP,.5,phase="day_night"),{"brightness_pct":30})
        for bad in ({"cct":{"mode":"adaptive"},"rgb":{"mode":"day_night"}},
                    {"brightness":{"mode":"adaptive"}},
                    {"brightness":{"mode":"fixed","value":True}},
                    {"rgb":{"mode":"fixed","value":[256,0,0]}}):
            with self.assertRaises(CatalogError):lights.validate({TV:bad})
        with self.assertRaises(CatalogError):
            lights.validate_target(TV,{"cct":{"mode":"fixed","value":2000}},CAP)

    def test_schema_one_is_read_without_rewrite_and_mixed_save_is_lossless(self):
        import json
        with TemporaryDirectory() as td:
            path=Path(td)/"lights.json"
            old={TV:row(True,True),"light.other":row(True,False,"rgb")}
            raw=json.dumps({"schema":1,"lights":old})
            path.write_text(raw)
            self.assertEqual(lights.read(path),old)
            self.assertEqual(path.read_text(),raw)
            converted=lights.policy(old[TV],CAP)
            self.assertEqual(converted,{"brightness":{"mode":"day_night"},"cct":{"mode":"adaptive"}})
            updated={**old,TV:converted}
            lights.write(path,updated)
            self.assertEqual(json.loads(path.read_text())["schema"],2)
            self.assertEqual(lights.read(path),updated)

    def test_explicit_action_values_override_policy_defaults_without_color_conflict(self):
        defaults={"brightness_pct":30,"color_temp_kelvin":3500}
        self.assertEqual(lights.with_defaults({"rgb_color":[1,2,3]},defaults),
                         {"brightness_pct":30,"rgb_color":[1,2,3]})
        self.assertEqual(lights.with_defaults({"brightness_step_pct":10},defaults),
                         {"brightness_step_pct":10,"color_temp_kelvin":3500})
        self.assertEqual(lights.with_defaults({"brightness_pct":80},defaults),
                         {"brightness_pct":80,"color_temp_kelvin":3500})

    def test_turn_on_uses_independent_policies_for_plain_and_current_profile(self):
        import test_ha_native_output as native
        from test_profiles import publish_profiles
        for data in ({}, {"profile":"current","color_source":"cct"}, {"brightness_pct":80}):
            app,ha,_=native.NativeLightIntegration().build([TV],tv="off")
            app.target_catalog={TV:CAP}
            app.light_settings={TV:{"brightness":{"mode":"day_night"},"cct":{"mode":"adaptive"}}}
            app.config["rooms"][0]["switches"][0]["bindings"]["double"]=parse_rule({"assignments":[
                {"entity_id":TV,"operation":"on","data":data}]})
            publish_profiles(app)
            with patch.object(app.solar_clock,"factor",return_value=.5):
                results,_=native.NativeLightIntegration().run_button(app)
            self.assertEqual(results[0]["state"],"sent")
            ha.execute.assert_called_once_with({"service":"light.turn_on","target":{"entity_id":[TV]},
                "data":{"brightness_pct":data.get("brightness_pct",30),"color_temp_kelvin":3500}})

    def test_named_global_key_retains_selected_brightness_and_zero_off(self):
        import test_ha_native_output as native
        from test_profiles import publish_profiles
        for brightness in (100,0):
            app,ha,_=native.NativeLightIntegration().build([TV],tv="off")
            app.target_catalog={TV:CAP}
            app.light_settings={TV:{"brightness":{"mode":"day_night"},"cct":{"mode":"adaptive"}}}
            app.config["rooms"][0]["switches"][0]["bindings"]["double"]=parse_rule({"assignments":[
                {"entity_id":TV,"operation":"on","data":{"profile":"day","color_source":"cct"}}]})
            snap=deepcopy(SNAP)
            snap["day"]["brightness"]=brightness
            snap["night"]["brightness"]=0
            publish_profiles(app,values={m:snap[m] for m in ("day","night")})
            app._next_adaptive=float("inf")
            with patch.object(app.solar_clock,"factor",return_value=.5):
                native.NativeLightIntegration().run_button(app)
            if brightness:
                ha.execute.assert_called_once_with({"service":"light.turn_on","target":{"entity_id":[TV]},
                    "data":{"brightness_pct":brightness,"color_temp_kelvin":3500}})
            else:
                # A zero-illumination profile must not wake a light with CCT.
                self.assertFalse(any(c.args[0]["service"]=="light.turn_on" for c in ha.execute.call_args_list))

    def test_named_global_sensor_profiles_use_adaptive_cct_from_first_on(self):
        import test_presence_modes as presence
        from test_sensor_engine import SOURCE,motion
        h=presence.PresenceModeTests()
        self.addCleanup(h.doCleanups)
        for mode,factor,expected in (("day",0,2700),("night",.5,3500),("day",None,4300)):
            a={"entity_id":TV,"operation":"on","modes":{"day":{"enabled":True,"data":{"profile":"day"},"off_delay_seconds":0},"night":{"enabled":True,"data":{"profile":"night"},"off_delay_seconds":0}}}
            helper,app,ha,engine=h.build(a,mode)
            app.target_catalog={TV:{**CAP,"rgb":False}}
            app._next_adaptive=float("inf")
            app.light_settings={TV:{"cct":{"mode":"adaptive"}}}
            engine.changed(SOURCE,motion("on"))
            with patch.object(app.solar_clock,"factor",return_value=factor):
                self.assertEqual(helper.run_job(app)[0]["state"],"sent")
            data=ha.execute.call_args.args[0]["data"]
            self.assertEqual(data["brightness_pct"],SNAP[mode]["brightness"])
            self.assertEqual(data["color_temp_kelvin"],expected)

    def test_named_global_schedule_and_custom_values(self):
        import test_schedules as schedules
        h=schedules.ScheduleTests()
        self.addCleanup(h.doCleanups)
        for data,expected in (({"profile":"day"},3500),({"color_temp_kelvin":5000},5000)):
            r=schedules.row(assignments=[{"entity_id":TV,"operation":"on","data":data}])
            helper,app,ha,engine=h.build(r)
            app.target_catalog={TV:{**CAP,"rgb":False}}
            app._next_adaptive=float("inf")
            app.light_settings={TV:{"cct":{"mode":"adaptive"}}}
            h.queue_now(engine,r)
            with patch.object(app.solar_clock,"factor",return_value=.5):
                self.assertEqual(helper.run_job(app)[0]["state"],"sent")
            self.assertEqual(ha.execute.call_args.args[0]["data"]["color_temp_kelvin"],expected)

    def test_adaptive_scheduler_reports_pause_once_and_recovers(self):
        from unittest.mock import Mock
        app,ha,_=auto_tests.AutoProfileTests().app()
        app.light_settings={TV:{"cct":{"mode":"adaptive"}}}
        app._home_profile=deepcopy(SNAP)
        app.sensor_engine.ready=True
        app.diagnostic=Mock()
        app._next_adaptive=0
        with patch.object(app,"_ha_metadata_current",return_value=False):
            app._tick_adaptive();app._tick_adaptive()
        app.diagnostic.assert_called_once_with("warning","adaptive_paused",reason="HA metadata unavailable")
        self.assertTrue(app._jobs.empty())
        with patch.object(app.solar_clock,"factor",return_value=.5):
            app._tick_adaptive()
        self.assertEqual(app._jobs.get_nowait()[3],"ADAPTIVE_CCT")
        app.diagnostic.assert_called_with("success","adaptive_resumed")

    def test_turn_on_with_fixed_policy_without_globals(self):
        import test_ha_native_output as native
        app,ha,_=native.NativeLightIntegration().build([TV],tv="off")
        app.target_catalog={TV:CAP}
        app.light_settings={TV:{"brightness":{"mode":"fixed","value":42},"rgb":{"mode":"fixed","value":[18,52,86]}}}
        app.config["rooms"][0]["switches"][0]["bindings"]["double"]=parse_rule({"assignments":[
            {"entity_id":TV,"operation":"on","data":{}}]})
        results,_=native.NativeLightIntegration().run_button(app)
        self.assertEqual(results[0]["state"],"sent")
        ha.execute.assert_called_once_with({"service":"light.turn_on","target":{"entity_id":[TV]},
            "data":{"brightness_pct":42,"rgb_color":[18,52,86]}})

    def test_table_readings_use_observed_ha_and_independent_policy_targets(self):
        settings={TV:row(True,True)}
        engine=SimpleNamespace(ready=True,states={TV:{"state":"on","attributes":{
            "brightness":128,"color_mode":"color_temp","color_temp_kelvin":3600,
            "rgb_color":[255,10,0]}}})
        self.assertEqual(lighting_readings(settings,{TV:CAP},engine,SNAP,.5)[TV],
            {"actual":{"brightness":50,"cct":3600},"desired":{"brightness":30,"cct":3500}})
        engine.states[TV]["state"]="off"
        self.assertEqual(lighting_readings(settings,{TV:CAP},engine,SNAP,.5)[TV]["actual"],{})
        engine.states[TV]["state"]="on";engine.ready=False
        self.assertEqual(lighting_readings(settings,{TV:CAP},engine,SNAP,.5)[TV]["actual"],{})
        self.assertEqual(lighting_readings(settings,{TV:CAP},engine,None,None)[TV]["desired"],{})

    def test_table_readings_fixed_and_active_color_mode(self):
        settings={TV:{"rgb":{"mode":"fixed","value":[18,52,86]}}}
        engine=SimpleNamespace(ready=True,states={TV:{"state":"on","attributes":{
            "color_mode":"rgb","rgb_color":[18,52,86],"color_temp_kelvin":3500}}})
        self.assertEqual(lighting_readings(settings,{TV:CAP},engine,None,None)[TV],
            {"actual":{"rgb":[18,52,86]},"desired":{"rgb":[18,52,86]}})
        engine.states[TV]["attributes"]["rgb_color"]=[True,52,86]
        self.assertEqual(lighting_readings(settings,{TV:CAP},engine,None,None)[TV]["actual"],{})
        self.assertEqual(lighting_readings(settings,{},engine,None,None)[TV],{"actual":{},"desired":{}})

    def test_solar_elevation_uses_ready_ha_cache_only(self):
        sun={"state":"below_horizon","attributes":{"elevation":-24.5}}
        engine=SimpleNamespace(ready=True,states={"sun.sun":sun})
        self.assertEqual(solar_elevation(engine),-24.5)
        sun["state"]="above_horizon";sun["attributes"]["elevation"]=12.3
        self.assertEqual(solar_elevation(engine),12.3)
        for value in (None,True,float("nan"),91,-91,"12"):
            sun["attributes"]["elevation"]=value
            self.assertIsNone(solar_elevation(engine))
        sun["attributes"]["elevation"]=0
        self.assertEqual(solar_elevation(engine),0)
        engine.ready=False
        self.assertIsNone(solar_elevation(engine))

    def test_lighting_source_uses_bounded_poll_fallback_without_restoring_runtime(self):
        now=datetime.now(timezone.utc)
        sun={"entity_id":"sun.sun","state":"below_horizon","attributes":{
            "elevation":-21.8,**{field:(now+timedelta(hours=i+1)).isoformat()
                                  for i,field in enumerate(lights.FIELDS)}}}
        observed={"state":"on","attributes":{"brightness":255,"color_mode":"color_temp","color_temp_kelvin":2008}}
        engine=SimpleNamespace(ready=False,states={})
        clock=lights.SolarClock();clock.reset("Asia/Almaty")
        app=SimpleNamespace(solar_clock=clock,_lighting_snapshot_at=100,
            _lighting_snapshot={TV:observed,"sun.sun":sun})
        source,factor,elevation,fallback=lighting_source(app,engine,now=105)
        self.assertTrue(fallback)
        self.assertEqual((factor,elevation),(0.,-21.8))
        self.assertEqual(lighting_readings({TV:row(True,True)},{TV:CAP},source,SNAP,factor)[TV]["actual"],
                         {"brightness":100,"cct":2008})
        self.assertFalse(engine.ready)
        self.assertIsNone(clock.factor())
        self.assertEqual(lighting_source(app,engine,now=131),(None,None,None,False))
        engine.ready=True;engine.states={TV:{"state":"off"},"sun.sun":{"state":"unavailable"}}
        source,factor,elevation,fallback=lighting_source(app,engine,now=106)
        self.assertIs(source,engine)
        self.assertFalse(fallback)
        self.assertIsNone(elevation)
        self.assertIsNone(factor)
        self.assertEqual(lighting_readings({TV:row(True,True)},{TV:CAP},source,SNAP,factor)[TV]["actual"],{})
        engine.states["sun.sun"]=sun
        clock.observe(sun)
        source,factor,elevation,fallback=lighting_source(app,engine,now=107)
        self.assertEqual((factor,elevation,fallback),(0.,-21.8,False))

    def test_cct_step_validation_and_exact_boundary(self):
        for value in (10,50,500):
            self.assertEqual(lights.cct_step(value),value)
        for value in (9,501,True,10.5,"50"):
            with self.assertRaises(CatalogError):lights.cct_step(value)
        state={"state":"on","attributes":{"color_mode":"color_temp","color_temp_kelvin":3476}}
        self.assertTrue(lights.cct_within_step(state,3500,50))
        state["attributes"]["color_temp_kelvin"]=3475
        self.assertFalse(lights.cct_within_step(state,3500,50))
        state["attributes"]["color_mode"]="rgb"
        self.assertFalse(lights.cct_within_step(state,3500,500))
        report={"state":"ON","color_mode":"color_temp","color_temp":419}
        self.assertTrue(lights.cct_within_step(report,2402,50,zigbee=True))
        self.assertFalse(lights.cct_within_step(report,2402,10,zigbee=True))
        report["state"]="OFF"
        self.assertFalse(lights.cct_within_step(report,2402,500,zigbee=True))

    def test_adaptive_step_does_not_log_or_send_small_changes(self):
        helper=auto_tests.AutoProfileTests();app,ha,_=helper.app()
        app.light_settings={TV:row(False,True)}
        app.sensor_engine.ready=True
        state=ha.read_domain_state.return_value
        state["attributes"].update(color_mode="color_temp",color_temp_kelvin=3480)
        app.sensor_engine.states[TV]=deepcopy(state)
        app._home_profile=deepcopy(SNAP)
        app.globals["adaptive_cct_step_k"]=50
        before=len(app.event_log.snapshot()["rows"])
        with patch.object(app.solar_clock,"factor",return_value=.5):
            app._adapt_home_profile(app._home_profile,adaptive_only=True)
            ha.execute.assert_not_called()
            self.assertEqual(len(app.event_log.snapshot()["rows"]),before)
            app.globals["adaptive_cct_step_k"]=10
            app._adapt_home_profile(app._home_profile,adaptive_only=True)
        ha.execute.assert_called_once_with({"service":"light.turn_on","target":{"entity_id":[TV]},"data":{"color_temp_kelvin":3500}})

    def test_quantized_target_and_exact_profile_endpoints(self):
        snap=deepcopy(SNAP)
        snap["day"]["color_temp_kelvin"]=4313
        snap["night"]["color_temp_kelvin"]=2707
        self.assertEqual(lights.nominal_cct(snap,0,50),2707)
        self.assertEqual(lights.nominal_cct(snap,1,50),4313)
        self.assertEqual(lights.nominal_cct(snap,.1,50),2850)
        self.assertEqual(lights.nominal_cct(snap,.1,100),2900)
        self.assertEqual(lights.adaptive_parameters(CAP,snap,.1,step=100),{"color_temp_kelvin":2900})
        self.assertEqual(lights.nominal_cct(snap,None,50),None)
        reverse={"day":snap["night"],"night":snap["day"]}
        self.assertEqual(lights.nominal_cct(reverse,1,50),2707)

    def test_solar_chart_and_readings_share_dispatch_target(self):
        clock=lights.SolarClock();clock.reset("UTC")
        now=dt(9)+timedelta(minutes=5)
        clock.observe({"entity_id":"sun.sun","state":"above_horizon","attributes":{
            "next_rising":dt(30).isoformat(),"next_noon":dt(12).isoformat(),"next_setting":dt(18).isoformat()}},now)
        factor=clock.factor(now)
        solar=lights.solar_presentation(clock,SNAP,factor,100,now)
        self.assertEqual(solar["estimated"],["next_rising"])
        self.assertEqual(solar["events"],{"next_rising":"06:00","next_noon":"12:00","next_setting":"18:00"})
        self.assertEqual(solar["timezone"],"UTC")
        self.assertEqual(solar["time"],"09:05")
        self.assertEqual(solar["target"],lights.nominal_cct(SNAP,factor,100))
        self.assertIn([solar["now"],solar["target"]],solar["points"])
        self.assertIn([.5,4300],solar["points"])
        self.assertEqual(solar["points"][0],[0,2700])
        self.assertEqual(solar["points"][-1],[1,2700])
        readings=lighting_readings({TV:row(False,True)},{TV:CAP},None,SNAP,factor,100)
        self.assertEqual(readings[TV]["desired"]["cct"],solar["target"])
        self.assertEqual(lights.parameters(row(False,True),CAP,SNAP,factor,step=100)["color_temp_kelvin"],solar["target"])
        clock.invalidate()
        self.assertEqual(lights.solar_presentation(clock,SNAP,None,100,now)["points"],[])

    def test_adaptive_final_read_matches_without_journal_entry(self):
        helper=auto_tests.AutoProfileTests();app,ha,_=helper.app()
        app.light_settings={TV:row(False,True)}
        app.sensor_engine.ready=True
        # Cached projection has not caught up with the fresh service-state read.
        app.sensor_engine.states[TV]={"entity_id":TV,"state":"on"}
        ha.read_domain_state.return_value["attributes"].update(color_mode="color_temp",color_temp_kelvin=3500)
        app._home_profile=deepcopy(SNAP)
        before=len(app.event_log.snapshot()["rows"])
        with patch.object(app.solar_clock,"factor",return_value=.5):
            app._adapt_home_profile(app._home_profile,adaptive_only=True)
        ha.execute.assert_not_called()
        self.assertEqual(len(app.event_log.snapshot()["rows"]),before)
