# Production Cloudinary Media Storage Configuration

This document outlines the environment variables required to configure persistent Cloudinary-compatible media storage in production.

## Configuration Variables (Environment Only)

- `USE_CLOUDINARY`: Set to `true` to enable Cloudinary storage (must be explicitly set for production).
- `CLOUDINARY_CLOUD_NAME`: Cloudinary cloud name.
- `CLOUDINARY_API_KEY`: API key for Cloudinary access.
- `CLOUDINARY_API_SECRET`: API secret for Cloudinary access.

## Storage Behavior

- **Development/Test**: Defaults to `django.core.files.storage.FileSystemStorage` (local storage).
- **Production**: Configured via `USE_CLOUDINARY=true` to use `cloudinary_storage.storage.MediaCloudinaryStorage`.
- **Validation**: If `USE_CLOUDINARY` is true in production, all required Cloudinary credentials must be present, otherwise startup will fail.
