import json
import os

import certs
import validate_tls

PEM = open(os.path.join(os.path.dirname(__file__), 'fixtures', 'leaf_cloudflare.pem')).read()

OPENSSL_OUT = """serial=e0d6e77a0dfe73170ed42975e4c2361a
issuer=CN=WE1,O=Google Trust Services,C=US
X509v3 Subject Alternative Name: 
    DNS:blog.api.www.cloudflare.com, DNS:www.cloudflare.com
-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEnfGICVa2pZkTEiFgjkNs2mS0aL9X
/u33pmg2sMbDTKRkVzEIw4g11vWThnofq66VeVjqWhZZA0A8f688ooGFkg==
-----END PUBLIC KEY-----
"""


def test_parse_openssl_output():
    out = certs.parse_openssl_output(OPENSSL_OUT)
    assert out['serial'] == 'E0D6E77A0DFE73170ED42975E4C2361A'
    assert out['issuer'] == 'CN=WE1,O=Google Trust Services,C=US'
    assert out['sans'] == ['DNS:blog.api.www.cloudflare.com', 'DNS:www.cloudflare.com']
    assert out['spki_sha256'].startswith('2a38b69b256696c09a11')   # = openssl pkey -outform DER | sha256


def test_cert_info_on_real_certificate():
    info = certs.cert_info(PEM)
    assert len(info['sha256']) == 64 and info['issuer'] and 'DNS:www.cloudflare.com' in info['sans']
    assert info['serial'] and info['spki_sha256']
    assert certs.cert_info('not a pem') is None


def test_field_matches():
    a = {'serial': 'S1', 'spki_sha256': 'K1', 'issuer': 'I', 'issuer_org': 'G'}
    assert certs.field_matches(a, [dict(a)]) == {'serial': True, 'spki_sha256': True, 'issuer': True,
                                                 'issuer_org': True}
    rotated = {'serial': 'S2', 'spki_sha256': 'K2', 'issuer': 'I', 'issuer_org': 'G'}   # renewed cert, same CA
    assert certs.field_matches(a, [rotated]) == {'serial': False, 'spki_sha256': False, 'issuer': True,
                                                 'issuer_org': True}
    ecdsa = {'serial': 'S3', 'spki_sha256': 'K3', 'issuer': 'J', 'issuer_org': 'G'}     # other intermediate, same CA org
    assert certs.field_matches(a, [ecdsa])['issuer_org'] is True
    assert certs.field_matches(None, [a]) is None


def test_issuer_org():
    assert certs.issuer_org('CN=WE2,O=Google Trust Services,C=US') == 'Google Trust Services'
    assert certs.issuer_org("CN=R11,O=Let's Encrypt,C=US") == "Let's Encrypt"
    assert certs.issuer_org(None) is None


def info(sha, issuer='I', sans=('DNS:a',)):
    return {'sha256': sha, 'issuer': issuer, 'sans': sorted(sans)}


def test_match_levels():
    assert certs.match_level(info('x'), [info('y'), info('x')]) == certs.EXACT
    assert certs.match_level(info('x'), [info('y')]) == certs.EQUIVALENT                # same issuer + SANs
    assert certs.match_level(info('x'), [info('y', issuer='J')]) == certs.MISMATCH
    assert certs.match_level(info('x'), [info('y', sans=('DNS:b',))]) == certs.MISMATCH
    assert certs.match_level(None, [info('y')]) is None
    assert certs.match_level(info('x'), [None]) is None


def test_analyze_end_to_end(tmp_path):
    atlas_file, vpn_file = tmp_path / 'atlas.jsonl', tmp_path / 'vpn.jsonl'
    with open(atlas_file, 'w') as f:
        for prb in (1, 2):
            f.write(json.dumps({'country': 'Turkey', 'domain': 'a.com',
                                'result': {'prb_id': prb, 'dst_addr': '1.1.1.1', 'cert': [PEM, 'chain']}}) + '\n')
            f.write(json.dumps({'country': 'Turkey', 'domain': 'b.com',
                                'result': {'prb_id': prb, 'dst_addr': '1.1.1.2', 'alert': 'handshake'}}) + '\n')
    with open(vpn_file, 'w') as f:
        f.write(json.dumps({'country': 'Turkey', 'domain': 'a.com', 'exit_ip': '9.9.9.9', 'dst_ip': '1.1.1.1', 'pem': PEM}) + '\n')
        f.write(json.dumps({'country': 'Turkey', 'domain': 'b.com', 'exit_ip': '9.9.9.9', 'dst_ip': '1.1.1.2', 'pem': PEM}) + '\n')
    measurements = tmp_path / 'measurements.csv'
    measurements.write_text('country,domain,hostname,measurement_id,created\n'
                            'Turkey,a.com,a.com,1,t\nTurkey,b.com,b.com,2,t\n')
    validate_tls.analyze(str(measurements), str(atlas_file), str(vpn_file), str(tmp_path), {'Turkey': ['a.com', 'b.com', 'c.com']})
    import csv
    row = next(csv.DictReader(open(tmp_path / 'tls_summary.csv')))
    # a.com: exact match; b.com: probes got no certificate -> not comparable
    assert row['tried'] == '2' and row['no_probe_cert'] == '1' and row['sample'] == '1'
    assert row['comparable'] == '1' and row['exact'] == '1' and row['exact_rate'] == '1.0' and row['pass_rate'] == '1.0'
    assert row['vpn_certs'] == '2' and row['exit_ip'] == '9.9.9.9'
    assert row['serial_match'] == '1/1' and row['key_match'] == '1/1' and row['all_three_match'] == '1/1'
    assert row['issuer_org_match'] == '1/1' and row['other_issuer_org_domains'] == ''


def test_next_batch_tops_up_the_shortfall():
    ranked = [f'd{i}.com' for i in range(1, 41)]
    assert validate_tls.next_batch(ranked, 0, None) == ranked[:30]           # round 1
    assert validate_tls.next_batch(ranked, 30, 26) == ranked[30:34]          # 4 short -> next 4 ranks
    assert validate_tls.next_batch(ranked, 34, 30) == []                     # done
    assert validate_tls.next_batch(ranked, 38, 25) == ranked[38:40]          # pool runs out


def test_analyze_keeps_first_target_comparable(tmp_path):
    atlas_file, vpn_file, measurements = tmp_path / 'atlas.jsonl', tmp_path / 'vpn.jsonl', tmp_path / 'm.csv'
    ranked = ['a.com', 'b.com', 'c.com']
    with open(atlas_file, 'w') as f, open(vpn_file, 'w') as g:
        for d in ranked:
            f.write(json.dumps({'country': 'Turkey', 'domain': d,
                                'result': {'prb_id': 1, 'dst_addr': '1.1.1.1', 'cert': [PEM]}}) + '\n')
            g.write(json.dumps({'country': 'Turkey', 'domain': d, 'exit_ip': '9.9.9.9', 'pem': PEM}) + '\n')
    measurements.write_text('country,domain,hostname,measurement_id,created\n' +
                            ''.join(f'Turkey,{d},{d},1,t\n' for d in ranked))
    validate_tls.analyze(str(measurements), str(atlas_file), str(vpn_file), str(tmp_path), {'Turkey': ranked}, target=2)
    import csv
    row = next(csv.DictReader(open(tmp_path / 'tls_summary.csv')))
    assert row['tried'] == '3' and row['comparable'] == '3' and row['sample'] == '2' and row['all_three_match'] == '2/2'
