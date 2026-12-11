"""Read any buyer's rules and any CSV of accounts. Placeholder: not built yet."""


class InputProblem(Exception):
    def __init__(self, problems):
        super().__init__("; ".join(problems))
        self.problems = problems


def load_buyer(buyer_dir):
    return {}


def read_accounts(csv_path, rules):
    return []


def score_accounts(accounts, rules):
    return []


def write_scores_csv(results, path):
    pass
