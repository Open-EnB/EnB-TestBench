"""Makes the test server's RSA key pair for the Westwood TCP key exchange (keys/test_rsa.ini): 512 bits, the size
of the retail key, public exponent 35 (0x23, the exponent EA's and Net-7's servers sent). The key protects nothing:
it only has to be one the client can encrypt to. Seeded, so the file is reproducible: python keys/make_key.py"""
import math
import os
import random

def probable_prime(r, bits):
    while True:
        n = r.getrandbits(bits) | (1 << (bits - 1)) | (1 << (bits - 2)) | 1
        if all(n % p for p in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)) and all(
                pow(r.randrange(2, n - 1), n - 1, n) == 1 for _ in range(40)):
            return n

r = random.Random('EnB-TestBench test server key 1')
e = 35
while True:
    p, q = probable_prime(r, 256), probable_prime(r, 256)
    phi = (p - 1) * (q - 1)
    if p != q and math.gcd(e, phi) == 1 and (p * q).bit_length() == 512:
        break
d = pow(e, -1, phi)
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'test_rsa.ini')
with open(out, 'w', newline='\n') as f:
    f.write('; The test server\'s RSA key pair (keys/make_key.py; hex, big-endian). Not a secret.\n[RSA]\n')
    for k, v in (('Modulus', p * q), ('Exponent', e), ('PrivateExponent', d), ('PrimeP', p), ('PrimeQ', q)):
        f.write(f'{k}={v:x}\n')
print(out)
