#!/bin/bash
# Create N network namespaces with veth pairs + NAT so each collector captures
# only its own traffic.
set +e
N=${1:-4}
EXT=$(ip route | awk '/default/ {print $5; exit}')
echo "external iface: $EXT"
sysctl -qw net.ipv4.ip_forward=1
for i in $(seq 1 $N); do
  ns=wf$i
  ip netns del $ns 2>/dev/null || true
  ip netns add $ns
  ip link del veth$i 2>/dev/null || true
  ip link add veth$i type veth peer name vpeer$i
  ip link set vpeer$i netns $ns
  ip addr add 10.200.$i.1/24 dev veth$i
  ip link set veth$i up
  ip netns exec $ns ip addr add 10.200.$i.2/24 dev vpeer$i
  ip netns exec $ns ip link set vpeer$i up
  ip netns exec $ns ip link set lo up
  ip netns exec $ns ip route add default via 10.200.$i.1
  mkdir -p /etc/netns/$ns
  cp /etc/resolv.conf /etc/netns/$ns/resolv.conf
  iptables -t nat -C POSTROUTING -s 10.200.$i.0/24 -o $EXT -j MASQUERADE 2>/dev/null || \
    iptables -t nat -A POSTROUTING -s 10.200.$i.0/24 -o $EXT -j MASQUERADE
  iptables -C FORWARD -i veth$i -o $EXT -j ACCEPT 2>/dev/null || iptables -A FORWARD -i veth$i -o $EXT -j ACCEPT
  iptables -C FORWARD -i $EXT -o veth$i -j ACCEPT 2>/dev/null || iptables -A FORWARD -i $EXT -o veth$i -j ACCEPT
  ( iptables -C FORWARD -p tcp --tcp-flags SYN,RST SYN -j TCPMSS --clamp-mss-to-pmtu 2>/dev/null || \
    iptables -A FORWARD -p tcp --tcp-flags SYN,RST SYN -j TCPMSS --clamp-mss-to-pmtu ) 2>/dev/null || true
  echo "netns $ns up"
done
