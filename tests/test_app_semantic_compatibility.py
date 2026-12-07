"""Member 4 integration contract with the upstream MiniLM query implementation."""
import unittest
from unittest.mock import patch

from queries import semantic
from etl.common import load_config


class SemanticCompatibilityTest(unittest.TestCase):
    def tearDown(self):
        semantic._get_local_embedder.cache_clear()

    def test_core_search_uses_etl_model_and_384_dimensions_without_openai(self):
        config = load_config()['embedding']
        self.assertEqual(config['provider'], 'local')
        self.assertEqual(config['model'], 'sentence-transformers/all-MiniLM-L6-v2')
        self.assertEqual(config['dimension'], 384)
        vector = [1.0] + [0.0] * 383
        payload = [{'paper_id': 'W100', 'score': 1.0}]
        with patch.object(semantic, 'local_embedder', return_value=lambda texts: [vector]) as encoder:
            with patch.object(semantic, 'aql', return_value=payload) as query:
                with patch('openai.OpenAI', side_effect=AssertionError('OpenAI must not be used')):
                    self.assertEqual(semantic.semantic_search(' graph ', limit=100), payload)
        encoder.assert_called_once_with(config['model'])
        sql = query.call_args.args[0]
        bindings = query.call_args.kwargs
        self.assertEqual(bindings, dict(model=config['model'], dimension=384, vector=vector, limit=20))
        self.assertIn('p.is_external == false AND p.is_active == true', sql)
        self.assertIn('p.embedding_model == @model', sql)
        self.assertIn('LENGTH(p.embedding) == @dimension', sql)
        self.assertIn('COSINE_SIMILARITY', sql)

    def test_dimension_mismatch_never_reaches_database(self):
        with patch.object(semantic, '_get_local_embedder', return_value=lambda texts: [[0.0] * 1536]):
            with patch.object(semantic, 'aql') as query:
                with self.assertRaisesRegex(ValueError, 'dimension'):
                    semantic.semantic_search('graph')
        query.assert_not_called()

    def test_empty_query_never_loads_model_or_queries_database(self):
        with patch.object(semantic, '_get_local_embedder') as encoder:
            with patch.object(semantic, 'aql') as query:
                self.assertEqual(semantic.semantic_search('  '), [])
        encoder.assert_not_called()
        query.assert_not_called()
