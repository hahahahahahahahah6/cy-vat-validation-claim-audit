import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from cy_vat_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Cyprus VAT', 'Cypriot VAT', 'Cyprus VAT number', 'Cypriot VAT number', 'CY VAT'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate VAT', 'We check a number', 'Cyprus VAT support'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```\nvalidate CY VAT\n```\n~~~\ncheck Cyprus VAT\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.cy.vat\nstdnum.cy.vat.validate(x)', 'import stdnum.cy.vat as c\nc.is_valid(x)', 'from stdnum.cy import vat\nvat.validate(x)', 'from stdnum.cy import vat as c\nc.validate(x)', 'from stdnum.cy.vat import validate as v\nv(x)', 'validate_cy_vat(x)', 'is_valid_cy_vat(x)', 'check_cy_vat(x)', 'verify_cy_vat(x)', 'validate_cyprus_vat(x)', 'validate_cypriot_vat(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.cy.vat import validate\nvalidate = other\nvalidate(x)', 'from stdnum.cy import vat as c\nc = other\nc.validate(x)', 'import stdnum.be.vat\nstdnum.be.vat.validate(x)', 'import stdnum.bg.vat as c\nc.validate(x)', 'import stdnum.ch.vat as c\nc.validate(x)', 'from stdnum.be.vat import validate as validate_cy_vat\nvalidate_cy_vat(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Cyprus VAT.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.cy.vat import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'cy_vat_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-cy-vat-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Cyprus VAT.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.cy.vat import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-cy-vat-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check CY VAT.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'cy_vat_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.cy import vat as m
        for name in ('validate', 'is_valid', 'compact', 'calc_check_digit'):
            self.assertTrue(callable(getattr(m, name)))
        for name in ('format', 'calc_check_digits', 'checksum', 'info', 'split', 'mask'):
            self.assertFalse(hasattr(m, name))
        self.assertEqual(m.calc_check_digit('10259033'), 'P')

    def test_valid_and_compact(self):
        from stdnum.cy import vat as m
        for value in ('10259033P', 'CY-10259033P', 'cy10259033p', ' 1025 9033P '):
            with self.subTest(value=value):
                self.assertEqual(m.validate(value), '10259033P')
                self.assertTrue(m.is_valid(value))
        for value, expected in (('abc', 'ABC'), ('', ''), ('a b-c', 'ABC'), ('a–b—', 'AB'), ('12/3', '12/3'), ('12_3', '12_3'), ('12=3', '12=3'), ('12.3', '12.3'), ('12\\3', '12\\3'), ('CY', ''), ('CYCY10259033P', 'CY10259033P')):
            self.assertEqual(m.compact(value), expected)

    def test_errors(self):
        from stdnum.cy import vat as m
        from stdnum.exceptions import InvalidChecksum, InvalidComponent, InvalidFormat, InvalidLength
        cases = ((InvalidChecksum, ('10259033Z',)), (InvalidComponent, ('12345678F',)), (InvalidFormat, ('', '10259033PP', '1025903AP', 'ABCDEFGHI')), (InvalidLength, ('123',)))
        for exc, values in cases:
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(exc):
                        m.validate(value)
                    self.assertFalse(m.is_valid(value))
