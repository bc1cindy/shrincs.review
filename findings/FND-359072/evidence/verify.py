#!/usr/bin/env python3
# Independent clean-room check for LSE-410694 / TASK-166708.
# Own secp521r1 arithmetic; does not import or execute any pinned/upstream code.
import csv, hashlib, sys

p = 2**521 - 1
n = 0x1FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFA51868783BF2F966B7FCC0148F709A5D03BB5C9B8899C47AEBB6FB71E91386409
b = 0x51953EB9618E1C9A1F929A21A0B68540EEA2DA725B99B315F3B8B489918EF109E156193951EC7E937B1652C0BD3BB1BF073573DF883D2C34F1EF451FD46B503F00
G = (0x00C6858E06B70404E9CD9E3ECB662395B4429C648139053FB521F828AF606B4D3DBAA14B5E77EFE75928FE1DC127A2FFA8DE3348B3C1856A429BF97E7E31C2E5BD66,
     0x011839296A789A3BC0045C8A5FB42C7D1BD998F54449579B446817AFBD17273E662C97EE72995EF42640C550B9013FAD0761353C7086A272C24088BE94769FD16650)

def add(P, Q):
    if P is None: return Q
    if Q is None: return P
    x1, y1 = P; x2, y2 = Q
    if x1 == x2 and (y1 + y2) % p == 0: return None
    if P == Q:
        if y1 == 0: return None
        lam = (3*x1*x1 - 3) * pow(2*y1, -1, p) % p
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, p) % p
    x3 = (lam*lam - x1 - x2) % p
    return (x3, (lam*(x1 - x3) - y1) % p)

def neg(P):
    return None if P is None else (P[0], (-P[1]) % p)

def mul(P, k):
    R = None; Q = P
    while k:
        if k & 1: R = add(R, Q)
        Q = add(Q, Q); k >>= 1
    return R

def tagged_hash(tag, msg):
    th = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(th + th + msg).digest()

def int_to_bytes(x, l): return x.to_bytes(l, 'big')
def raw_point_bytes(x, parity): return bytes([8 + 2*parity + (x >> 520)]) + int_to_bytes(x % 2**520, 65)
def raw_sig_bytes(R_bytes, s): return bytes([R_bytes[0] + 16 + 4*(s >> 520)]) + R_bytes[1:] + int_to_bytes(s % 2**520, 65)

def point_from_bytes(x):
    if len(x) != 66: return None
    h = x[0]
    if h < 8 or h > 11: return None
    u = (h & 1) * 2**520 + int.from_bytes(x[1:66], 'big')
    if u >= p: return None
    c = (pow(u, 3, p) - 3*u + b) % p
    y = pow(c, (p+1)//4, p)
    if pow(y, 2, p) != c: return None
    return (u, y if y % 2 == (h >> 1) & 1 else p - y)

def point_to_bytes(P):
    return bytes([8 + 2*(P[1] & 1) + (P[0] >> 520)]) + int_to_bytes(P[0] % 2**520, 65)

def scalar_from_bytes_checked(x):
    if len(x) != 66: return None
    h = x[0]
    if h not in (16, 20): return None
    s = ((h >> 2) & 1) * 2**520 + int.from_bytes(x[1:66], 'big')
    if s >= n: return None
    return s

def sig_parse(sig):
    if len(sig) != 131: return None
    h = sig[0]
    if h < 24 or h > 31: return None
    R_bytes = bytes([h & 11]) + sig[1:66]
    s = scalar_from_bytes_checked(bytes([h & 20]) + sig[66:131])
    if s is None: return None
    return R_bytes, s

def verify_spec(pk, msg, sig):
    P = point_from_bytes(pk)
    if P is None: return False
    parsed = sig_parse(sig)
    if parsed is None: return False
    R_bytes, s = parsed
    R = point_from_bytes(R_bytes)
    if R is None: return False
    e = int.from_bytes(tagged_hash('secp521r1-schnorr/challenge', point_to_bytes(R) + point_to_bytes(P) + msg), 'big')
    return mul(G, s) == add(R, mul(P, e))

def verify_mutant(pk, msg, sig, inf_token):
    # Clean-room model of a verifier whose infinity normalizes to inf_token and
    # compares encoded residual R' = sG - eP against signature's R bytes.
    P = point_from_bytes(pk)
    if P is None: return False
    parsed = sig_parse(sig)
    if parsed is None: return False
    R_bytes, s = parsed
    if R_bytes == inf_token:
        R = None; R_enc = inf_token
    else:
        R = point_from_bytes(R_bytes)
        if R is None: return False
        R_enc = point_to_bytes(R)
    e = int.from_bytes(tagged_hash('secp521r1-schnorr/challenge', R_enc + point_to_bytes(P) + msg), 'big')
    residual = add(mul(G, s), neg(mul(P, e)))
    residual_enc = inf_token if residual is None else point_to_bytes(residual)
    return residual_enc == R_bytes

base = 'scratch/LSE-410694/bip-schnorr-secp521r1'
rows = list(csv.DictReader(open(base + '/test-vectors.csv')))
prows = list(csv.DictReader(open(base + '/point-test-vectors.csv')))
sigrows = [r for r in rows if r['signature']]
print('data rows:', len(rows), 'rows with signatures:', len(sigrows), 'invalid-secret-key rows without signature:', len(rows)-len(sigrows), 'point rows:', len(prows))
print('CSV verification results among signature rows:', sum(1 for r in sigrows if r['verification result']=='TRUE'), 'TRUE,', sum(1 for r in sigrows if r['verification result']=='FALSE'), 'FALSE')
mism = []
r_x0 = []
r_xn = []
inf_rows = []
for r in rows:
    if r['signature']:
        sig = bytes.fromhex(r['signature'])
        pk = bytes.fromhex(r['public key'])
        msg = bytes.fromhex(r['message'])
        exp = r['verification result'] == 'TRUE'
        got = verify_spec(pk, msg, sig)
        if got != exp: mism.append((r['index'], exp, got))
        parsed = sig_parse(sig)
        if parsed:
            R_bytes, s = parsed
            R = point_from_bytes(R_bytes)
            if R and R[0] == 0: r_x0.append((r['index'], R_bytes[0], R[1] & 1, r['comment']))
            if R_bytes in (raw_point_bytes(n, 0), raw_point_bytes(n, 1)):
                r_xn.append((r['index'], R_bytes[0]))
            P = point_from_bytes(pk)
            if P and R is not None:
                e = int.from_bytes(tagged_hash('secp521r1-schnorr/challenge', point_to_bytes(R) + point_to_bytes(P) + msg), 'big')
                if add(mul(G, s), neg(mul(P, e))) is None:
                    inf_rows.append((r['index'], r['comment']))
print('spec mismatches:', mism)
print('rows with R.x == 0:', r_x0)
print('rows with R encoding X == n:', r_xn)
print('rows with sG - eP == infinity:', inf_rows)
print('point-test rows with X == n:', [r['index'] for r in prows if r['X'] and int(r['X'], 16) == n])
print('point-test X=0 rows:', [(r['index'], r['encoded point'][:4], r['comment']) for r in prows if r['X'] == '0'*132])
print('is_x(0):', point_from_bytes(raw_point_bytes(0, 0)) is not None, 'is_x(n):', point_from_bytes(raw_point_bytes(n, 0)) is not None)
print('sentinel matches raw_point_bytes(n,0):', raw_point_bytes(n, 0) == int_to_bytes(9, 1) + int_to_bytes(n, 66)[1:66])

# Check both mutants against all 103 rows.
tokens = {'odd-X0': raw_point_bytes(0, 1), 'X=n-sentinel': raw_point_bytes(n, 0)}
for name, tok in tokens.items():
    mm = []
    for r in rows:
        if not r['signature']: continue
        sig = bytes.fromhex(r['signature']); pk = bytes.fromhex(r['public key']); msg = bytes.fromhex(r['message'])
        exp = r['verification result'] == 'TRUE'
        got = verify_mutant(pk, msg, sig, tok)
        if got != exp: mm.append((r['index'], exp, got))
    print('mutant', name, 'mismatches on', len(sigrows), 'signature rows:', mm)

# Companion witnesses with d = 3, P = 3G, msg = zero^32.
d = 3
P = mul(G, d)
pk = point_to_bytes(P)
msg = bytes(32)
for name, Rb in [('odd-X0', raw_point_bytes(0, 1)), ('X=n-sentinel', raw_point_bytes(n, 0))]:
    e = int.from_bytes(tagged_hash('secp521r1-schnorr/challenge', Rb + pk + msg), 'big')
    s = (e * d) % n
    sig = raw_sig_bytes(Rb, s)
    print('witness', name, 'R0=%02x' % Rb[0], 'sig0=%02x' % sig[0], 's=%0132x' % s,
          'spec:', verify_spec(pk, msg, sig),
          'mutant:', verify_mutant(pk, msg, sig, tokens[name]))
