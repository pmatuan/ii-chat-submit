#!/bin/bash

# Get arguments or use defaults
EMAIL="${1:-demo@example.com}"
PASSWORD="${2:-ChangeMe123!}"
BASE_URL="${3:-http://localhost:7820}"
TASK="${4:-What is the weather in Vietnam?}"

echo "Configuration:"
echo "  Email: $EMAIL"
echo "  Base URL: $BASE_URL"
echo "  Task: $TASK"
echo ""

echo "Testing health check..."
curl -X GET "$BASE_URL/health"

echo -e "\n\nObtaining access token via login..."
LOGIN_RESPONSE=$(curl -s -X POST "$BASE_URL/v1/auth/login" \
    -H "Content-Type: application/json" \
    -d "{\"email\": \"$EMAIL\", \"password\": \"$PASSWORD\"}")

ACCESS_TOKEN=$(echo "$LOGIN_RESPONSE" | jq -r '.access_token // empty')

if [ -z "$ACCESS_TOKEN" ]; then
    echo "Login failed, attempting signup..."
    SIGNUP_RESPONSE=$(curl -s -X POST "$BASE_URL/v1/auth/signup" \
        -H "Content-Type: application/json" \
        -d "{\"email\": \"$EMAIL\", \"password\": \"$PASSWORD\"}")
    ACCESS_TOKEN=$(echo "$SIGNUP_RESPONSE" | jq -r '.access_token // empty')
    REFRESH_TOKEN=$(echo "$SIGNUP_RESPONSE" | jq -r '.refresh_token // empty')
else
    REFRESH_TOKEN=$(echo "$LOGIN_RESPONSE" | jq -r '.refresh_token // empty')
fi

if [ -z "$ACCESS_TOKEN" ]; then
    echo "Unable to obtain access token. Response:"
    echo "$LOGIN_RESPONSE"
    exit 1
fi

echo "Access token acquired."

echo -e "\n\nTesting chat endpoint..."
curl -X POST "$BASE_URL/v1/chat" \
    -H "Content-Type: application/json" \
    -H "Authorization: Bearer $ACCESS_TOKEN" \
    -d "{\"task\": \"$TASK\"}" | jq '.'

if [ -n "$REFRESH_TOKEN" ]; then
    echo -e "\n\nTesting token refresh..."
    curl -X POST "$BASE_URL/v1/auth/refresh" \
        -H "Content-Type: application/json" \
        -d "{\"refresh_token\": \"$REFRESH_TOKEN\"}" | jq '.'
fi
