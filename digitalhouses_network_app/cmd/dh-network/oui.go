package main

import (
	"bufio"
	"bytes"
	"compress/gzip"
	_ "embed"
	"encoding/hex"
	"log"
	"net"
	"strings"
	"sync"
)

//go:embed data/ieee_oui.tsv.gz
var ieeeOUIDatabase []byte

var (
	ieeeOUIOnce     sync.Once
	ieeeOUIByPrefix map[string]string
)

// macVendorFor returns the IEEE registrant for a globally administered unicast
// MAC address. The longest assigned prefix wins: MA-S, MA-M, then MA-L.
func macVendorFor(raw string) string {
	mac, err := net.ParseMAC(strings.TrimSpace(raw))
	if err != nil || len(mac) != 6 || mac[0]&0x03 != 0 {
		return ""
	}

	prefix := strings.ToUpper(hex.EncodeToString(mac))
	ieeeOUIOnce.Do(loadIEEEOUI)

	for _, length := range []int{9, 7, 6} {
		if vendor := ieeeOUIByPrefix[prefix[:length]]; vendor != "" {
			return vendor
		}
	}
	return ""
}

func loadIEEEOUI() {
	ieeeOUIByPrefix = make(map[string]string, 55000)
	reader, err := gzip.NewReader(bytes.NewReader(ieeeOUIDatabase))
	if err != nil {
		log.Printf("IEEE MAC registry unavailable: %v", err)
		return
	}
	defer reader.Close()

	scanner := bufio.NewScanner(reader)
	for scanner.Scan() {
		prefix, vendor, ok := strings.Cut(scanner.Text(), "\t")
		if !ok || vendor == "" || (len(prefix) != 6 && len(prefix) != 7 && len(prefix) != 9) {
			continue
		}
		ieeeOUIByPrefix[prefix] = vendor
	}
	if err := scanner.Err(); err != nil {
		log.Printf("IEEE MAC registry read failed: %v", err)
		return
	}
	log.Printf("Loaded %d IEEE MAC prefixes", len(ieeeOUIByPrefix))
}
