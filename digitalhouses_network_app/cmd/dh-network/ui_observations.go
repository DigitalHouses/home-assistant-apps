package main

import "time"

// Only timestamps known to be positive observations are displayed.
func rememberPositive(items map[string]string, key, value string) {
    at,err:=time.Parse(time.RFC3339,value)
    if err!=nil{return}
    old,_:=time.Parse(time.RFC3339,items[key])
    if at.After(old){items[key]=value}
}

// Enrich the UI snapshot, not the MAC-based inventory or Presence subscriptions.
func applyUIObservations(snap *DatabaseSnapshot, resolved IPv4Resolution, now time.Time) {
    byDevice:=map[string]map[string]string{}
    for _,e:=range snap.IPv4Evidence {
        switch e.Source {
        case "arp","local_interface":
            // Historical ARP/local-interface claims were always positive.
            if e.State!="observed" && e.State!="previous"{continue}
        case "ha_router":
            if e.State!="home"{continue}
        default:
            continue
        }
        if byDevice[e.DeviceID]==nil{byDevice[e.DeviceID]=map[string]string{}}
        rememberPositive(byDevice[e.DeviceID],e.Source,e.LastSeen)
    }
    for i:=range snap.Devices {
        d:=&snap.Devices[i]
        d.PositiveObservations=byDevice[d.ID]
        // A ping proves reachability of the IP, not the hardware identity.
        // Only attach it to the currently resolved address; never change mappings.
        if d.IPv4=="" || resolved.Addresses[d.ID]!=d.IPv4{continue}
        seen:=snap.ICMPPositive[d.IPv4]
        at,err:=time.Parse(time.RFC3339,seen)
        if err!=nil || at.After(now){continue}
        if d.PositiveObservations==nil{d.PositiveObservations=map[string]string{}}
        rememberPositive(d.PositiveObservations,"icmp",seen)
        if now.Sub(at)<=60*time.Second {
            d.Presence="online"
            old,_:=time.Parse(time.RFC3339,d.LastSeen)
            if at.After(old){d.LastSeen=seen}
        }
    }
}
