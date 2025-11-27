# Flask API Project

This is a Flask-based REST API project with Google OAuth integration, designed to work with a frontend application.

## Setup

1. Create a virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows use: venv\Scripts\activate
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Set up Google OAuth:
   - Go to the [Google Cloud Console](https://console.cloud.google.com/)
   - Create a new project or select an existing one
   - Enable the Google+ API
   - Go to Credentials
   - Create OAuth 2.0 Client ID
   - Add your frontend domain to authorized JavaScript origins (e.g., http://localhost:3000)
   - Create a `.env` file with the following variables:
     ```
     GOOGLE_CLIENT_ID=your_client_id
     SECRET_KEY=your_secret_key
     JWT_SECRET_KEY=your-jwt-secret-key
     ```

## Running the Application

1. Start the Flask server:
```bash
python app.py
```

The server will start at http://localhost:9000

## API Endpoints

- `GET /`: Welcome message
- `GET /health`: Health check endpoint
- `POST /auth/google`: Authenticate with Google OAuth token
  - Request body: `{ "token": "Google OAuth token from frontend" }`
  - Response: `{ "token": "JWT token", "user": {...} }`
- `GET /profile`: Get user profile (requires authentication)
  - Header: `Authorization: Bearer <jwt_token>`
  - Response: `{ "user": {...} }`

## Authentication Flow

1. Frontend implements Google OAuth login (using Google Sign-In button)
2. After successful Google login, frontend receives OAuth token
3. Frontend sends OAuth token to `/auth/google`
4. Backend verifies token and returns JWT token
5. Frontend stores JWT token and uses it for authenticated requests
6. Protected routes require `Authorization: Bearer <jwt_token>` header

## Frontend Integration

Example of how to integrate with a React frontend using Google OAuth:

```javascript
// Using Google OAuth library
const handleGoogleLogin = async (googleResponse) => {
  try {
    const response = await fetch('http://localhost:9000/auth/google', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        token: googleResponse.credential,
      }),
    });
    
    const data = await response.json();
    // Store JWT token
    localStorage.setItem('token', data.token);
    // Store user data or update state
    setUser(data.user);
  } catch (error) {
    console.error('Authentication failed:', error);
  }
};

// Making authenticated requests
const fetchProfile = async () => {
  const token = localStorage.getItem('token');
  const response = await fetch('http://localhost:9000/profile', {
    headers: {
      'Authorization': `Bearer ${token}`,
    },
  });
  const data = await response.json();
  return data.user;
};
```

## Development

The application runs in debug mode by default and will auto-reload when code changes are detected.

### CORS Configuration

The API is configured to accept requests from `http://localhost:3000`. If your frontend runs on a different origin, update the CORS configuration in `app.py`.


brew install python mysql pkg-config

// for ubuntu
sudo apt install -y pkg-config default-libmysqlclient-dev
sudo apt install build-essential default-libmysqlclient-dev python3-dev
