# Triplet Prime Sums

You are given $Q$ questions. The $i$-th question consists of $q_i$ and asks you to find the number of ways to write $q_i$ as the sum of three primes.

Order does not matter. For example, $2 + 3 + 5$ and $5 + 2 + 3$ count as the same way.

## Input Format

The first line contains $Q$.

Then follow $Q$ lines. The $i$th of these lines contains $q_i$.

## Constraints

- $1 \le Q \le 10^5$
- $0 \le q_i \le 10^5$

## Output Format

Output $Q$ lines. The $i$th line should contain the answer to the $i$th question.

## Sample Input 0

```text
3
5
10
15
```

## Sample Output 0

```text
0
1
3
```

## Explanation 0

1. $5$ is less than three times the smallest prime, $2$, so it cannot be written as the sum of three primes.
2. $10 = 2 + 3 + 5$. This is the only way to write $10$ as the sum of three primes.
3. $15$ can be written as the sum of three primes in the following three ways:
   - $15 = 2 + 2 + 11$
   - $15 = 3 + 5 + 7$
   - $15 = 5 + 5 + 5$
