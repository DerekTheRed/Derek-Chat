"""ML-KEM-768, the quantum-safe key exchange (FIPS 203). The cryptography library's version is used if it has one.
Android's copy of that library is older and doesn't, so there's one written out here that gives the same results."""
import hashlib
import hmac
import os

Q, N, K = 3329, 256, 3
SEED, PUBLIC, CIPHERTEXT = 64, 1184, 1088  # bytes


def _bit_reverse(number):
    return int(f"{number:07b}"[::-1], 2)


ZETAS = [pow(17, _bit_reverse(i), Q) for i in range(128)]
GAMMAS = [pow(17, 2 * _bit_reverse(i) + 1, Q) for i in range(128)]


def _ntt(f):
    f, i, length = list(f), 1, 128
    while length >= 2:
        for start in range(0, N, 2 * length):
            zeta, i = ZETAS[i], i + 1
            for j in range(start, start + length):
                t = zeta * f[j + length] % Q
                f[j + length], f[j] = (f[j] - t) % Q, (f[j] + t) % Q
        length //= 2
    return f


def _inverse_ntt(f):
    f, i, length = list(f), 127, 2
    while length <= 128:
        for start in range(0, N, 2 * length):
            zeta, i = ZETAS[i], i - 1
            for j in range(start, start + length):
                t = f[j]
                f[j], f[j + length] = (t + f[j + length]) % Q, zeta * (f[j + length] - t) % Q
        length *= 2
    return [value * 3303 % Q for value in f]  # 3303 is 1/128


def _multiply(f, g):
    out = []
    for i, gamma in enumerate(GAMMAS):
        a, b, c, d = f[2 * i], f[2 * i + 1], g[2 * i], g[2 * i + 1]
        out += ((a * c + b * d % Q * gamma) % Q, (a * d + b * c) % Q)
    return out


def _add(f, g):
    return [(a + b) % Q for a, b in zip(f, g)]


def _dot(row, column):
    total = [0] * N
    for f, g in zip(row, column):
        total = _add(total, _multiply(f, g))
    return total


def _pack(values, bits):
    number = 0
    for value in reversed(values):
        number = number << bits | value
    return number.to_bytes(len(values) * bits // 8, "little")


def _unpack(data, bits):
    number, mask = int.from_bytes(data, "little"), (1 << bits) - 1
    return [number >> i * bits & mask for i in range(len(data) * 8 // bits)]


def _compress(f, bits):
    return [((value << bits) + Q // 2) // Q & (1 << bits) - 1 for value in f]


def _decompress(f, bits):
    return [(value * Q + (1 << bits - 1)) >> bits for value in f]


def _uniform(seed):
    """Random numbers below Q, always the same ones for a seed."""
    size, found = 840, []
    while True:
        stream, found = hashlib.shake_128(seed).digest(size), []
        for i in range(0, size, 3):
            a, b, c = stream[i:i + 3]
            found += [value for value in (a | (b & 15) << 8, b >> 4 | c << 4) if value < Q]
        if len(found) >= N:
            return found[:N]
        size += 168


def _small(seed, number):
    """Random numbers from -2 to 2."""
    bits = int.from_bytes(hashlib.shake_256(seed + bytes([number])).digest(128), "little")
    found = []
    for i in range(N):
        four = bits >> 4 * i & 15
        found.append(((four & 1) + (four >> 1 & 1) - (four >> 2 & 1) - (four >> 3)) % Q)
    return found


def _matrix(rho):
    return [[_uniform(rho + bytes([j, i])) for j in range(K)] for i in range(K)]


def _encrypt(public, message, randomness):
    t = [_unpack(public[384 * i:384 * i + 384], 12) for i in range(K)]
    a = _matrix(public[384 * K:])
    y = [_ntt(_small(randomness, i)) for i in range(K)]
    u = [_add(_inverse_ntt(_dot([a[j][i] for j in range(K)], y)), _small(randomness, K + i)) for i in range(K)]
    noise = _add(_small(randomness, 2 * K), _decompress(_unpack(message, 1), 1))
    v = _add(_inverse_ntt(_dot(t, y)), noise)
    return b"".join(_pack(_compress(f, 10), 10) for f in u) + _pack(_compress(v, 4), 4)


class OwnPublicKey:
    def __init__(self, data):
        self.data = data

    @classmethod
    def from_public_bytes(cls, data):
        if len(data) != PUBLIC or any(value >= Q for value in _unpack(data[:384 * K], 12)):
            raise ValueError("Bad public key")
        return cls(bytes(data))

    def public_bytes_raw(self):
        return self.data

    def encapsulate(self, message=None):
        """Returns (shared secret, ciphertext). message is only for tests."""
        message = message or os.urandom(32)
        both = hashlib.sha3_512(message + hashlib.sha3_256(self.data).digest()).digest()
        return both[:32], _encrypt(self.data, message, both[32:])


class OwnPrivateKey:
    def __init__(self, seed):
        both = hashlib.sha3_512(seed[:32] + bytes([K])).digest()
        rho, sigma = both[:32], both[32:]
        a = _matrix(rho)
        self.seed, self.reject = seed, seed[32:]
        self.s = [_ntt(_small(sigma, i)) for i in range(K)]
        t = [_add(_dot(a[i], self.s), _ntt(_small(sigma, K + i))) for i in range(K)]
        self.public = b"".join(_pack(f, 12) for f in t) + rho

    @classmethod
    def generate(cls):
        return cls(os.urandom(SEED))

    @classmethod
    def from_seed_bytes(cls, seed):
        if len(seed) != SEED:
            raise ValueError("Bad seed")
        return cls(bytes(seed))

    def private_bytes_raw(self):
        return self.seed

    def public_key(self):
        return OwnPublicKey(self.public)

    def decapsulate(self, ciphertext):
        """A damaged ciphertext gives a secret that nobody else has, instead of an error."""
        if len(ciphertext) != CIPHERTEXT:
            raise ValueError("Bad ciphertext")
        ciphertext = bytes(ciphertext)
        u = [_decompress(_unpack(ciphertext[320 * i:320 * i + 320], 10), 10) for i in range(K)]
        v = _decompress(_unpack(ciphertext[320 * K:], 4), 4)
        hidden = _inverse_ntt(_dot(self.s, [_ntt(f) for f in u]))
        message = _pack(_compress([(a - b) % Q for a, b in zip(v, hidden)], 1), 1)
        both = hashlib.sha3_512(message + hashlib.sha3_256(self.public).digest()).digest()
        good = hmac.compare_digest(ciphertext, _encrypt(self.public, message, both[32:]))
        return both[:32] if good else hashlib.shake_256(self.reject + ciphertext).digest(32)


try:
    from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey, MLKEM768PublicKey
except ImportError:
    MLKEM768PrivateKey, MLKEM768PublicKey = OwnPrivateKey, OwnPublicKey
